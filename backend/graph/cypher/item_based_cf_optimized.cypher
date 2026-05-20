// ============================================================
// item_based_cf_optimized.cypher
// OPTIMIZED Item-Based Collaborative Filtering — Precomputed SIMILAR_TO_ITEM Edges
//
// HLD §6.5.4 (OPTIMIZED engine, GDS-precomputed similarity),
// §6.5.5 (engine toggle — this file is the 'optimized' path for item-based),
// §4.5 (XAI payload — IDENTICAL contract to item_based_cf.cypher RETURN schema),
// NFR-1 (≤500ms p95 target — this engine is the NFR-1 responsible path),
// NFR-2 (dual-mode — baseline and optimized return identical envelopes).
//
// PURPOSE
//   Item-based recommendation using precomputed (:Movie)-[:SIMILAR_TO_ITEM {score}]->(:Movie)
//   edges written by precompute_similarity.cypher at backend startup. Replaces the
//   multi-hop on-demand shared-rater + tag-genome computation of item_based_cf.cypher
//   with a single bounded traversal of precomputed item-item similarity edges.
//
//   The response envelope and §4.5 XAI payload are IDENTICAL to item_based_cf.cypher.
//   The two queries are contract-preserving — the backend service layer routes between
//   them based on the ?engine= query parameter (§6.5.5) without changing the response
//   shape. The only difference visible in the response is similaritySignal value
//   ('GDS_NODE_SIMILARITY_ITEM' vs 'TAG_GENOME_OVERLAP'/'SHARED_RATER').
//
// ALGORITHM
//   1. Anchor (me:User {userId:$userId}) via C1 (NodeUniqueIndexSeek — O(1)).
//   2. Collect me's rated movie IDs for seen-item exclusion (one traversal).
//   3. Pick the user's high-rated SEED movies: RATED edges >= $minRating, ordered by
//      timestamp DESC, capped to $maxSeeds (default 30). Mirrors the bounded-seed
//      pattern in user_based_cf_optimized.cypher. Prevents super-node fan-out.
//   4. UNWIND seeds → for each seed MATCH (seed)-[s:SIMILAR_TO_ITEM]->(candidate:Movie):
//      read precomputed top-K item-item similarity edges from precompute_similarity.cypher.
//      Filter: candidate NOT in seenIds AND candidate <> seed. Single bounded hop.
//      No multi-hop expansion, no on-demand similarity computation, no GDS call.
//   5. Aggregate per candidate:
//        rawScore(candidate) = SUM(s.score * userSeedRating)
//        over all seeds reaching that candidate via SIMILAR_TO_ITEM edges.
//        Also track the seed contributing the maximum single (s.score * userSeedRating)
//        product as bestSeed — this is the XAI sourceMovie (explains which seed movie
//        most strongly drove the recommendation).
//   6. Min-max normalize rawScore to similarityScore [0,1] over the candidate set.
//      Uses the same reduce/CASE idiom as user_based_cf_optimized.cypher.
//   7. Return top $limit movies with full §4.5 XAI payload.
//
// RETURN columns — IDENTICAL to item_based_cf.cypher (contract-preserving)
//   movieId                    : int
//   title                      : string
//   year                       : int
//   similarityScore            : float 0.0–1.0  (min-max normalised rawScore)
//   recType                    : string          always 'ITEM_BASED'
//   similaritySignal           : string          'GDS_NODE_SIMILARITY_ITEM'
//   sourceMovie                : map {movieId, title}  best contributing seed (NOT null)
//   neighbourCount             : null            always null for item-based (matches baseline)
//   supportingRatingThreshold  : float           echo of $minRating
//
// similaritySignal value: 'GDS_NODE_SIMILARITY_ITEM'
//   Analogous to 'GDS_NODE_SIMILARITY' used in user_based_cf_optimized.cypher.
//   Matches the algorithm used to build SIMILAR_TO_ITEM edges in
//   precompute_similarity.cypher: gds.nodeSimilarity, Jaccard over the bipartite
//   RATED incidence, nodeLabels:['Movie']. The '_ITEM' suffix distinguishes this
//   signal string from the user-side 'GDS_NODE_SIMILARITY'.
//   If precompute_similarity.cypher is switched to gds.knn.write (Cosine), update
//   this value to 'GDS_KNN_COSINE_ITEM' and update README.md accordingly.
//
// PARAMETERS
//   $userId    : int   — authenticated user (from JWT; C1 anchor seek; never hardcoded)
//   $minRating : float — minimum rating for the user's seed movies (e.g. 4.0)
//                        Seeds must meet this threshold; surfaced as supportingRatingThreshold
//   $maxSeeds  : int   — maximum seed movies to expand from (default 30)
//                        Consistent with user_based_cf_optimized.cypher bounding style.
//                        Prevents super-node fan-out for users with large rating histories.
//   $limit     : int   — maximum recommendations to return (max 100, HLD §4.2)
//
// FORMULA
//   rawScore(candidate) = SUM over all seeds s reaching candidate via SIMILAR_TO_ITEM:
//                           ( s.score * userSeedRating )
//   where:
//     s.score         = Jaccard similarity between seed and candidate
//                       (precomputed by gds.nodeSimilarity.write; value in [0,1])
//     userSeedRating  = the authenticated user's actual rating of that seed movie
//                       (extracted from the RATED edge; in [0.5, 5.0])
//   The product (s.score * userSeedRating) weights each item-item similarity signal
//   by how strongly the user rated the seed — seeds rated higher contribute more.
//   Summing across seeds: if the same candidate is reachable from multiple seeds,
//   all contributions accumulate, rewarding candidates similar to many liked seeds.
//
// PERFORMANCE EXPECTATION (NFR-1: ≤500ms p95)
//   This is a single anchor seek + collect of seenIds + bounded seed selection +
//   one hop over precomputed top-K SIMILAR_TO_ITEM edges + normalization. There is
//   NO multi-hop co-rater expansion, NO tag-genome join, NO on-demand similarity
//   computation, and NO GDS call at request time.
//   Expected cost profile:
//     - Seed collection: at most $maxSeeds RATED edges traversed (typically << total).
//     - SIMILAR_TO_ITEM walk: at most $maxSeeds * topK_precompute (30 × 50 = 1500)
//       edge traversals — bounded and predictable.
//     - Aggregation: over the candidate set arising from SIMILAR_TO_ITEM fan-out.
//     - Total intermediate rows are bounded: no unbounded multi-hop expansion exists.
//   All of item_based_cf.cypher's co-rater expansion and genome-tag join are eliminated.
//   The ≤500ms p95 goal (NFR-1) is achievable via this bounded traversal.
//
// SCORING AMBIGUITY (surfaced per role constraint)
//   The rawScore formula SUM(s.score * userSeedRating) is a deliberate design choice
//   that departs from item_based_cf.cypher's dual-signal (shared-rater + tag-genome)
//   approach. Here the precomputed Jaccard score already encodes co-rater overlap;
//   no tag-genome signal is applied. The weighting of the user's seed rating is
//   equivalent to the user_based_cf_optimized.cypher formula shape: similarity × rating.
//   If the product team wants to apply a tag-genome boost on top of the precomputed
//   SIMILAR_TO_ITEM score, that requires a second hop to HAS_GENOME_TAG at request
//   time (which degrades latency). Treat the current formula as the preferred
//   single-signal optimized path; tag-genome remains available in the baseline engine.
// ============================================================

// -------------------------------------------------------
// STEP 1: Anchor on the authenticated user (NodeUniqueIndexSeek via C1).
//         Collect seen movie IDs for exclusion in one traversal.
//         Uses OPTIONAL MATCH so users who have rated nothing still proceed
//         (empty seenIds list — all candidates qualify for exclusion check).
// -------------------------------------------------------
MATCH (me:User {userId: $userId})
OPTIONAL MATCH (me)-[:RATED]->(seenMovie:Movie)
WITH me,
     collect(seenMovie.movieId) AS seenIds

// -------------------------------------------------------
// STEP 2: Pick the user's high-rated seed movies.
//         - Filter to RATED edges with rating >= $minRating.
//         - Order by timestamp DESC to prioritise recent taste signals.
//         - Cap to $maxSeeds (default 30) to bound SIMILAR_TO_ITEM fan-out.
//         This bounding pattern is IDENTICAL to user_based_cf_optimized.cypher
//         and mirrors the $topSeeds cap in item_based_cf.cypher.
// -------------------------------------------------------
MATCH (me)-[r:RATED]->(seed:Movie)
WHERE r.rating >= $minRating
WITH me, seenIds, seed, r.rating AS userSeedRating
ORDER BY r.timestamp DESC
LIMIT $maxSeeds

// -------------------------------------------------------
// STEP 3: Walk precomputed SIMILAR_TO_ITEM edges to candidate movies.
//         Each (seed)-[:SIMILAR_TO_ITEM {score}]->(candidate) edge was written
//         by gds.nodeSimilarity.write at startup — score is Jaccard similarity
//         over the bipartite RATED incidence (nodeLabels:['Movie']), in [0,1].
//         Filters applied here (single bounded hop):
//           - NOT candidate.movieId IN seenIds : seen-item exclusion
//           - candidate <> seed                : self-match exclusion
//         No multi-hop expansion; no co-rater traversal; no on-demand compute.
// -------------------------------------------------------
MATCH (seed)-[s:SIMILAR_TO_ITEM]->(candidate:Movie)
WHERE NOT candidate.movieId IN seenIds
  AND candidate <> seed

// -------------------------------------------------------
// STEP 4: Aggregate per candidate movie.
//         rawScore = SUM(s.score * userSeedRating) — item similarity weighted
//         by the user's affinity for the seed. Accumulates across all seeds
//         that have a SIMILAR_TO_ITEM edge to this candidate.
//
//         bestSeedScore tracks the maximum (s.score * userSeedRating) product
//         seen for this candidate across all its contributing seeds.
//         The corresponding seed is the XAI sourceMovie.
//
//         We collect seed metadata alongside the product to identify bestSeed
//         in STEP 5 without a second traversal.
// -------------------------------------------------------
WITH candidate,
     sum(s.score * userSeedRating)   AS rawScore,
     collect({
       seedMovieId:    seed.movieId,
       seedTitle:      seed.title,
       contribution:   s.score * userSeedRating
     })                               AS seedContributions

// -------------------------------------------------------
// STEP 5: Identify the best contributing seed for XAI (sourceMovie).
//         bestSeed = the seed whose (s.score * userSeedRating) product was
//         highest for this candidate. Resolves the sourceMovie without a
//         second traversal by selecting the max-contribution element from
//         the seedContributions list.
// -------------------------------------------------------
WITH candidate,
     rawScore,
     reduce(
       best = {seedMovieId: null, seedTitle: null, contribution: -1.0},
       sc IN seedContributions |
         CASE WHEN sc.contribution > best.contribution THEN sc ELSE best END
     ) AS bestSeed

// -------------------------------------------------------
// STEP 6: Collect all candidates for min-max normalization.
//         Matches the normalization block idiom in user_based_cf_optimized.cypher.
//         Guard: return nothing if no candidates found.
// -------------------------------------------------------
WITH collect({
       movieId:     candidate.movieId,
       title:       candidate.title,
       year:        candidate.year,
       rawScore:    rawScore,
       seedMovieId: bestSeed.seedMovieId,
       seedTitle:   bestSeed.seedTitle
     }) AS candidates

WHERE size(candidates) > 0

// -------------------------------------------------------
// STEP 7: Compute min and max for normalization.
//         Uses reduce/CASE idiom consistent with user_based_cf_optimized.cypher.
// -------------------------------------------------------
WITH candidates,
     reduce(mn = 1.0e18, c IN candidates | CASE WHEN c.rawScore < mn THEN c.rawScore ELSE mn END) AS minRaw,
     reduce(mx = 0.0,    c IN candidates | CASE WHEN c.rawScore > mx THEN c.rawScore ELSE mx END) AS maxRaw

// -------------------------------------------------------
// STEP 8: Unwind and apply min-max normalization → [0.0, 1.0].
//         When all rawScores are equal (single candidate or all tied),
//         normScore = 0.0 (consistent with all other optimized query files).
// -------------------------------------------------------
UNWIND candidates AS c
WITH c,
     CASE
       WHEN maxRaw = minRaw THEN 0.0
       ELSE (c.rawScore - minRaw) / (maxRaw - minRaw)
     END AS normScore

// -------------------------------------------------------
// STEP 9: Return top $limit with full §4.5 XAI payload.
//         RETURN columns are IDENTICAL to item_based_cf.cypher — same field
//         names, same types, same ordering. Engine toggle is contract-preserving.
//
//         similaritySignal = 'GDS_NODE_SIMILARITY_ITEM' — reports the precompute
//         algorithm (gds.nodeSimilarity, Jaccard, nodeLabels:['Movie']).
//         The '_ITEM' suffix mirrors 'GDS_NODE_SIMILARITY' on the user-based side
//         and is consistent with precompute_similarity.cypher's chosen algorithm.
//         Update to 'GDS_KNN_COSINE_ITEM' if precompute_similarity.cypher is
//         switched to gds.knn.write with Cosine metric.
//
//         sourceMovie is always populated (NOT null) for item-based recommendations
//         — the best contributing seed is always known from STEP 5.
//         This matches the baseline item_based_cf.cypher sourceMovie contract.
//
//         neighbourCount is null — not applicable for item-based CF.
//         Matches baseline item_based_cf.cypher (consistent with README §3).
// -------------------------------------------------------
RETURN
  c.movieId                       AS movieId,
  c.title                         AS title,
  c.year                          AS year,
  normScore                       AS similarityScore,
  'ITEM_BASED'                    AS recType,
  'GDS_NODE_SIMILARITY_ITEM'      AS similaritySignal,
  { movieId: c.seedMovieId,
    title:   c.seedTitle }        AS sourceMovie,
  null                            AS neighbourCount,
  $minRating                      AS supportingRatingThreshold
ORDER BY normScore DESC
LIMIT $limit;
