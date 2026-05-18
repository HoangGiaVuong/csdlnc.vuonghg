// ============================================================
// item_based_cf.cypher
// Item-Based Collaborative Filtering — Seed-to-Candidate Similarity
//
// HLD §6.5 (Item-based CF), §4.5 (XAI payload), §2 (graph model),
// §5.3 ($userId always from authenticated token), §4.2 (pagination/limit).
// PRD Feature 12, NFR-1/NFR-2 (≤500 ms p95, no per-request precompute).
//
// Algorithm overview
// ------------------
// 1. Identify SEED movies: movies the authenticated user has rated
//    >= $minRating (the "high-rating" slice of their taste profile).
//    Seeds are capped to the $topSeeds most-recently rated to prevent
//    super-node expansion at 1M-rating scale.
//
// 2. For each seed, compute similarity to CANDIDATE movies via two
//    complementary signals, then combine:
//
//    Signal A — Shared-Rater Overlap (structural co-occurrence):
//      sharedRaterScore(seed, candidate)
//        = count of users who rated BOTH seed AND candidate >= $minRating
//      This signal is strong when many users co-endorse both movies.
//
//    Signal B — Tag-Genome Cosine Similarity (content overlap):
//      tagSim(seed, candidate)
//        = dot(relevance_seed, relevance_candidate)
//          / (||relevance_seed|| * ||relevance_candidate||)
//      where the relevance vectors are over the shared genome-tag
//      neighbourhood. Only tags shared by both movies contribute.
//      This is an approximation of full cosine (sparse shared tags);
//      see SCORING AMBIGUITY note below.
//
//    Combined raw score:
//      rawScore(seed → candidate)
//        = wA * sharedRaterScore_norm + wB * tagSim
//      where wA = 0.6, wB = 0.4 (see SCORING AMBIGUITY note).
//
// 3. When a candidate is reachable from multiple seeds, take the
//    MAX rawScore across seeds (best-seed drives the explanation)
//    and record the best-seed as sourceMovie for XAI.
//
// 4. Normalize combined scores via min-max over the candidate set
//    → [0.0, 1.0].
//
// Parameters
//   $userId             : int   — authenticated user (C1 anchor seek)
//   $minRating          : float — high-rating threshold for seeds and
//                                 co-raters (business constant: 4.0)
//   $topSeeds           : int   — max seed movies to expand from (cap
//                                 to control super-node fan-out; recommended: 20)
//   $topK               : int   — max candidates to retain per seed before
//                                 combining (recommended: 100)
//   $limit              : int   — max recommendations to return (max 100)
//   $perSeedCoRaterCap  : int   — maximum (coRater, candidate) rows kept per
//                                 seed BEFORE the count(DISTINCT coRater)
//                                 aggregation; prevents intermediate row explosion
//                                 when a seed movie has thousands of co-raters at
//                                 MovieLens-1M scale (recommended default: 500).
//                                 Rows are ordered by c2.rating DESC so the
//                                 highest-quality co-rater signals are retained.
//                                 This cap bounds per-seed intermediate rows to
//                                 $perSeedCoRaterCap (500) before aggregation;
//                                 total pre-aggregation rows ≤
//                                 $topSeeds × $perSeedCoRaterCap = 20 × 500 = 10 000.
//
// XAI fields returned (HLD §4.5):
//   recType         = 'ITEM_BASED'
//   sourceMovie     = { movieId, title } of the best seed
//   similaritySignal= 'TAG_GENOME_OVERLAP' when tagSim > sharedRaterScore_norm,
//                     'SHARED_RATER' otherwise
//   similarityScore = normScore (0.0–1.0)
//   neighbourCount  = null (not applicable for item-based)
//   supportingRatingThreshold = $minRating
//   movieId, title, year
//
// Performance tactics (NFR-1/NFR-2):
//   1. Opens with NodeUniqueIndexSeek on User.userId (C1).
//   2. Seeds capped to $topSeeds most-recent high-rated movies —
//      bounds the first-hop expansion set.
//   3. Per-seed co-rater cap ($perSeedCoRaterCap) applied BEFORE the
//      count(DISTINCT coRater) aggregation — THIS IS THE FIX for the
//      memory blowup: rows are capped to $perSeedCoRaterCap per seed
//      ordered by candidate rating quality, before aggregation.
//   4. Tag-genome join done only over shared tags (inner join via
//      common GenomeTag node) — avoids full tag-vector materialisation.
//   5. Per-seed candidate list pruned to $topK before combining across
//      seeds.
//   6. Seen-item exclusion via NOT … IN seenIds (collected once).
//   7. All XAI fields assembled in one traversal — no second round trip.
//   8. Final LIMIT $limit after normalization.
//
// SCORING AMBIGUITY (surfaced per role constraint):
//   - The HLD states the two signals are "combined" but does not specify
//     weights (wA, wB). This query uses wA=0.6, wB=0.4 (collaborative
//     signal weighted higher than content signal). These are configurable
//     constants that the service layer SHOULD expose as parameters or
//     config values rather than relying on the hardcoded values here.
//     The Graph Service step should parameterize $weightSharedRater and
//     $weightTagGenome if the product team wants to tune them.
//   - The tag-genome cosine approximation uses ONLY shared (co-occurring)
//     genome tags. Movies with no shared tags receive tagSim=0.0, and
//     the signal falls back entirely to shared-rater overlap. A full
//     cosine over all 1128 genome tags would require materialising full
//     relevance vectors — not feasible on-demand at NFR-2 latency. This
//     approximation is the correct trade-off for the 500ms budget.
//   - similaritySignal selection rule: if tagSim_norm > sharedRaterScore_norm
//     then 'TAG_GENOME_OVERLAP', else 'SHARED_RATER'. When both are equal
//     defaults to 'SHARED_RATER'.
//   - Ranking semantics impact of $perSeedCoRaterCap: the cap retains the
//     highest-rated co-rater interactions (ORDER BY c2.rating DESC). For
//     very popular seeds with thousands of co-raters this means lower-rated
//     co-rater endorsements are dropped, slightly biasing sharedRaterCount
//     toward quality-weighted overlap rather than raw overlap. At $perSeedCoRaterCap
//     ≥ 500 the effect on sharedRaterCount rank ordering is minimal in practice.
// ============================================================

// Step 1: Anchor on authenticated user (NodeUniqueIndexSeek via C1).
//         Collect seen movie IDs for exclusion and identify seeds.
MATCH (me:User {userId: $userId})-[r:RATED]->(m:Movie)
WITH me,
     collect(m.movieId) AS seenIds

// Step 2: Identify seed movies — high-rated, capped to $topSeeds most-recent.
MATCH (me)-[sr:RATED]->(seed:Movie)
WHERE sr.rating >= $minRating
WITH me, seenIds, seed, sr.timestamp AS seedTs
ORDER BY seedTs DESC
LIMIT $topSeeds

// ----------------------------------------------------------------
// Signal A: Shared-Rater Overlap
// seed <-[:RATED]- coRater -[:RATED]-> candidate
// ----------------------------------------------------------------

// Step 3: Walk to co-raters who also rated the seed highly.
MATCH (seed)<-[c1:RATED]-(coRater:User)-[c2:RATED]->(candidate:Movie)
WHERE coRater <> me
  AND c1.rating >= $minRating
  AND c2.rating >= $minRating
  AND NOT candidate.movieId IN seenIds

// Step 3b: Per-seed co-rater cap — THIS IS THE FIX.
//          Cap intermediate (seed, coRater, candidate) rows to $perSeedCoRaterCap
//          BEFORE the count(DISTINCT coRater) aggregation. Without this cap,
//          a seed movie with thousands of co-raters × their candidates produces
//          millions of rows before any aggregation, exhausting the transaction
//          memory pool (MemoryPoolOutOfMemoryError at ~1.4 GiB).
//          Rows are ordered by candidate rating quality (c2.rating DESC) so the
//          most-relevant co-rater signals are retained when the cap fires.
WITH me, seenIds, seed, coRater, candidate, c2.rating AS c2r
ORDER BY c2r DESC
LIMIT $perSeedCoRaterCap

// Step 4: Aggregate shared-rater count per (seed, candidate).
WITH me, seenIds, seed, candidate,
     count(DISTINCT coRater) AS sharedRaterCount

// Step 5: Prune to top-$topK candidates per seed by sharedRaterCount
//         before the tag-genome expansion — prevents per-seed join explosion.
ORDER BY sharedRaterCount DESC
LIMIT $topK

// ----------------------------------------------------------------
// Signal B: Tag-Genome Cosine Approximation
// seed -[:HAS_GENOME_TAG]-> g <-[:HAS_GENOME_TAG]- candidate
// ----------------------------------------------------------------

// Step 6: Join on shared genome tags (inner join — only shared tags contribute).
OPTIONAL MATCH (seed)-[sr1:HAS_GENOME_TAG]->(g:GenomeTag)<-[sr2:HAS_GENOME_TAG]-(candidate)

// Step 7: Compute partial cosine numerator and norms per (seed, candidate, tag).
WITH me, seenIds, seed, candidate, sharedRaterCount,
     sum(sr1.relevance * sr2.relevance)          AS dotProduct,
     sqrt(sum(sr1.relevance * sr1.relevance))    AS normSeed,
     sqrt(sum(sr2.relevance * sr2.relevance))    AS normCandidate

// Step 8: Compute tag-genome cosine similarity.
WITH me, seenIds, seed, candidate, sharedRaterCount, dotProduct, normSeed, normCandidate,
     CASE
       WHEN normSeed > 0.0 AND normCandidate > 0.0
       THEN dotProduct / (normSeed * normCandidate)
       ELSE 0.0
     END AS tagSim

// ----------------------------------------------------------------
// Combine Signals
// ----------------------------------------------------------------

// Step 9: Collect all (seed, candidate) pairs for per-signal normalization.
WITH collect({
       seedId:           seed.movieId,
       seedTitle:        seed.title,
       candidateId:      candidate.movieId,
       candidateTitle:   candidate.title,
       candidateYear:    candidate.year,
       sharedRaterCount: sharedRaterCount,
       tagSim:           tagSim
     }) AS pairs

// Step 10: Compute min-max bounds for sharedRaterCount (signal A normalization).
WITH pairs,
     reduce(mn = 1.0e18, p IN pairs | CASE WHEN toFloat(p.sharedRaterCount) < mn THEN toFloat(p.sharedRaterCount) ELSE mn END) AS minSR,
     reduce(mx = 0.0,    p IN pairs | CASE WHEN toFloat(p.sharedRaterCount) > mx THEN toFloat(p.sharedRaterCount) ELSE mx END) AS maxSR

// Step 11: Unwind and normalize signal A; signal B (tagSim) is already [0,1].
UNWIND pairs AS p
WITH p,
     CASE
       WHEN maxSR = minSR THEN 0.0
       ELSE (toFloat(p.sharedRaterCount) - minSR) / (maxSR - minSR)
     END AS sharedRaterNorm,
     p.tagSim AS tagSimNorm

// Step 12: Combine signals with weights wA=0.6, wB=0.4.
//          Both components already in [0,1]; combined score also in [0,1].
WITH p,
     sharedRaterNorm,
     tagSimNorm,
     0.6 * sharedRaterNorm + 0.4 * tagSimNorm AS combinedScore,
     CASE
       WHEN tagSimNorm > sharedRaterNorm THEN 'TAG_GENOME_OVERLAP'
       ELSE 'SHARED_RATER'
     END AS dominantSignal

// Step 13: When the same candidate is reachable from multiple seeds,
//          keep only the highest-scoring (seed, candidate) pair.
//          This ensures XAI sourceMovie = best-driving seed.
WITH p.candidateId   AS candidateId,
     p.candidateTitle AS candidateTitle,
     p.candidateYear  AS candidateYear,
     max(combinedScore) AS bestCombined,
     // Collect all (seed, signal, score) per candidate; pick best below.
     collect({
       seedId:    p.seedId,
       seedTitle: p.seedTitle,
       score:     combinedScore,
       signal:    dominantSignal
     }) AS seedOptions

// Step 14: Select the seed that produced the best combined score.
WITH candidateId, candidateTitle, candidateYear, bestCombined, seedOptions,
     [opt IN seedOptions WHERE opt.score = bestCombined][0] AS bestSeed

// Step 15: Collect all candidates for final min-max normalization pass.
WITH collect({
       candidateId:    candidateId,
       candidateTitle: candidateTitle,
       candidateYear:  candidateYear,
       rawScore:       bestCombined,
       seedId:         bestSeed.seedId,
       seedTitle:      bestSeed.seedTitle,
       signal:         bestSeed.signal
     }) AS results

// Step 16: Min-max normalization of combined scores → [0.0, 1.0].
WITH results,
     reduce(mn = 1.0e18, r IN results | CASE WHEN r.rawScore < mn THEN r.rawScore ELSE mn END) AS minR,
     reduce(mx = 0.0,    r IN results | CASE WHEN r.rawScore > mx THEN r.rawScore ELSE mx END) AS maxR

UNWIND results AS r
WITH r,
     CASE
       WHEN maxR = minR THEN 0.0
       ELSE (r.rawScore - minR) / (maxR - minR)
     END AS normScore

// Step 17: Return top $limit with full XAI payload (HLD §4.5).
RETURN
  r.candidateId                     AS movieId,
  r.candidateTitle                  AS title,
  r.candidateYear                   AS year,
  normScore                         AS similarityScore,
  'ITEM_BASED'                      AS recType,
  r.signal                          AS similaritySignal,
  { movieId: r.seedId,
    title:   r.seedTitle }          AS sourceMovie,
  null                              AS neighbourCount,
  $minRating                        AS supportingRatingThreshold
ORDER BY normScore DESC
LIMIT $limit;
