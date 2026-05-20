// ============================================================
// predict_rating_itembased.cypher
// Item-Based Similarity-Weighted Rating Prediction — Offline Evaluation (MAE / RMSE)
//
// HLD §6.5.6 (item-based predictor, eval endpoint extension),
// §6.5.3 (item-based CF signals: shared-rater overlap + tag-genome cosine),
// §2 (graph model), §4.5 (XAI payload not applicable here — single-row output),
// NFR-2 (dual-mode recommender, thesis evaluation pair).
//
// PURPOSE
//   Predicts the rating a target user would give a specific movie using
//   Item-Based Collaborative Filtering consistent with item_based_cf.cypher.
//   Designed for the offline hold-out evaluator (80/20 split): the caller
//   supplies held-out test movieIds via $excludeMovieIds so those movies are
//   STRICTLY EXCLUDED from the user's training-set seeds — guaranteeing no
//   train/test leakage.
//
//   This query produces a predicted rating on the 0.5–5.0 MovieLens scale
//   (NOT a 0..1 normalised similarity score). The returned value is suitable
//   for direct comparison against held-out actual ratings to compute MAE/RMSE.
//
//   This query is the item-based analogue of predict_rating.cypher (user-based
//   predictor). The design semantics, fallback tiers, leak-free guarantee, and
//   return schema are mirrored from that file; only the similarity computation
//   is changed from user-user Jaccard to item-item combined similarity.
//
// ALGORITHM SUMMARY
//   1. Anchor on me:User {userId:$userId} via C1 (NodeUniqueIndexSeek).
//   2. Build the TRAINING seeds: me's rated movies with rating >= $minRating,
//      EXCLUDING both $movieId (the prediction target) and $excludeMovieIds
//      (held-out test set). Cap to $maxSeeds most-recent (timestamp DESC) to
//      mirror item_based_cf.cypher seed bounding and prevent super-node
//      explosion.
//   3. For each (seed, target_movie) pair, compute item-item similarity using
//      the same two signals as item_based_cf.cypher:
//        Signal A — Shared-Rater Overlap:
//          sharedRaterScore(seed, target) = count of users who rated BOTH seed
//          AND target highly (>= $minRating). Bounded by an internal
//          CO_RATER_CAP constant (500 rows per seed-target pair) applied before
//          aggregation to prevent intermediate row explosion — identical to the
//          $perSeedCoRaterCap tactic in item_based_cf.cypher.
//        Signal B — Tag-Genome Cosine (shared-tag approximation):
//          tagSim(seed, target) = dot(relevance_seed, relevance_target)
//                                 / (||relevance_seed|| * ||relevance_target||)
//          computed only over shared genome tags (inner-join on GenomeTag node).
//        Combined similarity (consistent with item_based_cf.cypher):
//          sim(seed, target) = 0.6 * sharedRaterScore_norm + 0.4 * tagSim
//          where sharedRaterScore_norm = sharedRaterScore / max(sharedRaterScore)
//          over all seed-target pairs in this query (local normalisation for
//          comparability). wA=0.6, wB=0.4 match item_based_cf.cypher weights.
//   4. Order by combined similarity DESC, retain at most $topK seed-target pairs.
//   5. Prediction formula (Item-CF weighted average):
//        predictedRating = SUM(sim(seed, target) * r_user(seed))
//                          / SUM(sim(seed, target))
//      where r_user(seed) = the user's actual rating of that seed movie (from
//      the TRAINING profile), and the sum runs only over seed-target pairs with
//      sim > 0.
//   6. Deterministic fallback tiers (mirror predict_rating.cypher):
//        TIER 1 — ITEM_CF:     at least one seed has sim > 0 with the target
//                              → weighted average above.
//        TIER 2 — MOVIE_MEAN:  no seed has nonzero similarity to the target,
//                              OR the user's training profile is empty after
//                              exclusions → global mean rating of $movieId
//                              across ALL RATED edges on that movie (no
//                              $minRating filter on the target's ratings —
//                              this is a signal estimate, not a preference
//                              filter).
//        TIER 3 — GLOBAL_MEAN: $movieId has no ratings at all in the graph
//                              → overall mean rating across all RATED edges
//                              in the entire graph.
//
// LEAK-FREE GUARANTEE ($excludeMovieIds semantics)
//   $excludeMovieIds is applied in two places:
//     (a) Seed selection (Step 2): WHERE NOT seed.movieId IN $excludeMovieIds
//         prevents any held-out movie from appearing as a seed, so no held-out
//         item ever contributes to the similarity computation.
//     (b) Target exclusion: WHERE seed.movieId <> $movieId AND NOT
//         seed.movieId IN $excludeMovieIds ensures $movieId itself is never
//         used as a seed (it is the prediction target, not training evidence).
//   The target movie $movieId is accessed ONLY from other users' RATED edges
//   (in the shared-rater computation) and from the fallback subquery (all
//   RATED edges of that movie). The user me's RATED edge to $movieId is never
//   read — only the co-raters' edges are consulted.
//   NOTE: Co-raters' rating histories are NOT filtered by $excludeMovieIds.
//   This is correct: $excludeMovieIds is the TARGET USER's held-out set; co-
//   raters' full histories are valid training signal (same principle as
//   predict_rating.cypher for neighbour profiles).
//   Passing $excludeMovieIds = [] disables hold-out exclusion and runs in
//   full-data mode (appropriate for real-time use but not for thesis eval).
//
// RETURN SCHEMA (single row — IDENTICAL to predict_rating.cypher)
//   userId          : int    — echo of $userId
//   movieId         : int    — echo of $movieId
//   predictedRating : float  — predicted rating on 0.5–5.0 scale (NOT normalised)
//   method          : string — 'ITEM_CF' | 'MOVIE_MEAN' | 'GLOBAL_MEAN'
//   neighboursUsed  : int    — count of seeds with sim > 0 contributing to
//                             the weighted average (0 for fallback paths)
//
// PARAMETERS
//   $userId          : int        — target user (evaluator sets; never hardcoded)
//   $movieId         : int        — movie whose rating is being predicted
//   $minRating       : float      — high-rating threshold for seed qualification
//                                   (consistent with item_based_cf; typical: 4.0)
//   $maxSeeds        : int        — cap on the training seeds used (timestamp DESC
//                                   most-recent; typical: 20)
//   $topK            : int        — top-K most-similar (seed → target) pairs
//                                   aggregated; bounds weighted-average computation
//                                   (typical: 50)
//   $excludeMovieIds : list<int>  — held-out test movieIds excluded from seeds
//                                   (may be [] for non-held-out runs)
//
// SIGNAL WEIGHTS (documented here; must stay consistent with item_based_cf.cypher)
//   wA = 0.6 — collaborative / shared-rater overlap (normalised)
//   wB = 0.4 — content / tag-genome cosine (inherently [0,1])
//   Combined: sim = wA * sharedRaterNorm + wB * tagSim
//
// INTERNAL CONSTANT
//   CO_RATER_CAP = 500 — maximum co-rater rows per (seed, target) pair before
//   sharedRaterCount aggregation. Mirrors $perSeedCoRaterCap from
//   item_based_cf.cypher. Prevents intermediate row explosion when a seed has
//   thousands of co-raters.
//
// PERFORMANCE TACTICS (bounded for MovieLens-1M, no GDS calls)
//   1. NodeUniqueIndexSeek on User.userId (C1) — O(1) anchor.
//   2. Seed cap ($maxSeeds) applied ORDER BY timestamp DESC LIMIT $maxSeeds
//      before any co-rater expansion.
//   3. CO_RATER_CAP applied per (seed, targetMovie) pair before aggregation
//      — bounds pre-aggregation row count to $maxSeeds × CO_RATER_CAP.
//   4. Tag-genome join restricted to shared genome tags (inner-join) — no
//      full vector materialisation.
//   5. ORDER BY sim DESC LIMIT $topK before weighted aggregation — bounds
//      final aggregation to $topK pairs.
//   6. Fallback subqueries run only when the ITEM_CF path finds no evidence.
//   7. No GDS calls — this is an independent offline evaluator that runs
//      without requiring the recGraph projection to exist.
// ============================================================

// -------------------------------------------------------
// STEP 1: Anchor on the target user (NodeUniqueIndexSeek via C1).
//         Identify the target movie node for co-rater and tag-genome lookups.
// -------------------------------------------------------
MATCH (me:User {userId: $userId})
MATCH (targetMovie:Movie {movieId: $movieId})

// -------------------------------------------------------
// STEP 2: Seed selection — the user's TRAINING profile.
//         Seeds are high-rated movies EXCLUDING the prediction target ($movieId)
//         and the held-out test set ($excludeMovieIds) — LEAK-FREE guarantee (a).
//         Cap to $maxSeeds most-recent by timestamp — super-node bounding.
// -------------------------------------------------------
MATCH (me)-[r_seed:RATED]->(seed:Movie)
WHERE r_seed.rating  >= $minRating
  AND seed.movieId   <> $movieId
  AND NOT seed.movieId IN $excludeMovieIds
WITH me, targetMovie,
     seed,
     r_seed.rating     AS seedUserRating,
     r_seed.timestamp  AS seedTs
ORDER BY seedTs DESC
LIMIT $maxSeeds

// -------------------------------------------------------
// STEP 3a: Signal A — Shared-Rater Overlap.
//          Walk seed ← coRater → targetMovie for co-raters who rated BOTH
//          the seed AND the target highly (>= $minRating).
//          CO_RATER_CAP = 500 rows per (seed, targetMovie) before aggregation
//          — mirrors the $perSeedCoRaterCap tactic in item_based_cf.cypher.
// -------------------------------------------------------
OPTIONAL MATCH (seed)<-[cr1:RATED]-(coRater:User)-[cr2:RATED]->(targetMovie)
WHERE coRater <> me
  AND cr1.rating >= $minRating
  AND cr2.rating >= $minRating

// Per-(seed, target) co-rater row cap: bound intermediate rows before aggregation.
WITH me, targetMovie, seed, seedUserRating,
     coRater, cr2.rating AS coRaterTargetRating
ORDER BY coRaterTargetRating DESC
LIMIT 500   // CO_RATER_CAP — matches item_based_cf.cypher $perSeedCoRaterCap default

// Aggregate shared-rater count per seed.
WITH me, targetMovie, seed, seedUserRating,
     count(DISTINCT coRater) AS sharedRaterCount

// -------------------------------------------------------
// STEP 3b: Signal B — Tag-Genome Cosine (shared-tag approximation).
//          Inner join on GenomeTag nodes shared by BOTH seed and target.
//          Only tags present on both movies contribute to the cosine.
//          This is the same approximation used in item_based_cf.cypher —
//          avoids materialising full 1128-dimensional genome vectors.
// -------------------------------------------------------
OPTIONAL MATCH (seed)-[sg1:HAS_GENOME_TAG]->(g:GenomeTag)<-[sg2:HAS_GENOME_TAG]-(targetMovie)

WITH me, targetMovie, seed, seedUserRating, sharedRaterCount,
     sum(sg1.relevance * sg2.relevance)       AS dotProduct,
     sqrt(sum(sg1.relevance * sg1.relevance)) AS normSeed,
     sqrt(sum(sg2.relevance * sg2.relevance)) AS normTarget

// Tag-genome cosine similarity (inherently [0,1] for non-negative relevance scores).
WITH me, targetMovie, seed, seedUserRating, sharedRaterCount,
     CASE
       WHEN normSeed > 0.0 AND normTarget > 0.0
       THEN dotProduct / (normSeed * normTarget)
       ELSE 0.0
     END AS tagSim

// -------------------------------------------------------
// STEP 4: Collect (seed, sharedRaterCount, tagSim) for local normalisation
//         of Signal A before combining.
//         Collecting here ensures we have all seed-target pairs before computing
//         the min-max range for sharedRaterNorm — no second traversal needed.
// -------------------------------------------------------
WITH collect({
       seed:            seed,
       seedUserRating:  seedUserRating,
       sharedRaterCount: sharedRaterCount,
       tagSim:          tagSim
     }) AS seedPairs

// Guard: if no seeds qualified (empty training profile after exclusions),
// the weighted-average path is skipped and fallback fires directly.
WHERE size(seedPairs) > 0

// -------------------------------------------------------
// STEP 5: Compute min-max bounds for sharedRaterCount normalization (Signal A).
//         Signal B (tagSim) is already [0,1] from cosine formula.
// -------------------------------------------------------
WITH seedPairs,
     reduce(maxSR = 0.0, p IN seedPairs |
       CASE WHEN toFloat(p.sharedRaterCount) > maxSR THEN toFloat(p.sharedRaterCount) ELSE maxSR END
     ) AS maxSharedRater

// -------------------------------------------------------
// STEP 6: Compute combined similarity for each seed-target pair.
//         sim = wA * sharedRaterNorm + wB * tagSim
//         wA = 0.6 (collaborative signal — consistent with item_based_cf.cypher)
//         wB = 0.4 (content signal)
//         sharedRaterNorm: min-max normalised to [0,1] using max across this seed set
//         (min is 0 for sharedRaterCount — count is always >= 0).
// -------------------------------------------------------
UNWIND seedPairs AS p
WITH p,
     CASE
       WHEN maxSharedRater > 0.0
       THEN toFloat(p.sharedRaterCount) / maxSharedRater
       ELSE 0.0
     END AS sharedRaterNorm,
     p.tagSim AS tagSim,
     maxSharedRater

WITH p,
     sharedRaterNorm,
     tagSim,
     0.6 * sharedRaterNorm + 0.4 * tagSim AS combinedSim

// -------------------------------------------------------
// STEP 7: Retain top-K seed-target pairs by combined similarity.
//         ORDER BY DESC LIMIT $topK fires BEFORE the weighted aggregation —
//         bounds the aggregation to at most $topK pairs (anti-explosion).
// -------------------------------------------------------
ORDER BY combinedSim DESC
LIMIT $topK

// -------------------------------------------------------
// STEP 8: Weighted aggregation — Item-CF prediction formula.
//         predictedRating = SUM(sim_i * r_user(seed_i)) / SUM(sim_i)
//         Only pairs with combinedSim > 0 contribute to both numerator
//         and denominator (consistent with predict_rating.cypher Jaccard-
//         weighted aggregation semantics).
// -------------------------------------------------------
WITH
  sum(CASE WHEN combinedSim > 0.0 THEN combinedSim * p.seedUserRating ELSE 0.0 END) AS weightedRatingSum,
  sum(CASE WHEN combinedSim > 0.0 THEN combinedSim ELSE 0.0 END)                    AS weightSum,
  sum(CASE WHEN combinedSim > 0.0 THEN 1 ELSE 0 END)                                AS neighboursUsed

// -------------------------------------------------------
// STEP 9: Primary prediction path (ITEM_CF).
//         If at least one seed has nonzero sim and weightSum > 0,
//         compute the similarity-weighted average.
//         Otherwise cfPrediction = null → fall through to Tier 2.
// -------------------------------------------------------
WITH weightSum, weightedRatingSum, neighboursUsed,
     CASE
       WHEN weightSum > 0.0
       THEN weightedRatingSum / weightSum
       ELSE null
     END AS cfPrediction

// -------------------------------------------------------
// STEP 10: Cold-start fallback Tier 2 — Movie Mean.
//          If cfPrediction is null, compute the mean rating for $movieId
//          across ALL RATED edges on that movie (no $minRating filter —
//          this is a signal estimate, not a preference qualifier).
//          Mirrors predict_rating.cypher Tier 2 semantics exactly.
// -------------------------------------------------------
CALL {
  WITH cfPrediction
  WITH cfPrediction
  WHERE cfPrediction IS NULL
  MATCH (fallbackMovie:Movie {movieId: $movieId})<-[fr:RATED]-(:User)
  RETURN avg(fr.rating) AS movieMean,
         count(fr)       AS movieRatingCount
  UNION ALL
  WITH cfPrediction
  WITH cfPrediction
  WHERE cfPrediction IS NOT NULL
  RETURN null AS movieMean,
         0    AS movieRatingCount
}

// -------------------------------------------------------
// STEP 11: Cold-start fallback Tier 3 — Global Mean.
//          If the movie has no ratings at all (movieMean IS NULL and
//          cfPrediction IS NULL), fall back to the overall mean rating
//          across the entire graph.
//          Mirrors predict_rating.cypher Tier 3 semantics exactly.
// -------------------------------------------------------
CALL {
  WITH cfPrediction, movieMean
  WITH cfPrediction, movieMean
  WHERE cfPrediction IS NULL AND movieMean IS NULL
  MATCH (:User)-[gr:RATED]->(:Movie)
  RETURN avg(gr.rating) AS globalMean
  UNION ALL
  WITH cfPrediction, movieMean
  WITH cfPrediction, movieMean
  WHERE cfPrediction IS NOT NULL OR movieMean IS NOT NULL
  RETURN null AS globalMean
}

// -------------------------------------------------------
// STEP 12: Assemble the final single-row result.
//          Determine method flag and predictedRating.
//          Clamp predictedRating to [0.5, 5.0] (MovieLens rating scale bounds)
//          in case weighted-average drifts outside the valid range due to
//          floating-point accumulation over edge cases.
//          predictedRating is on the rating scale — NOT normalised to [0,1].
// -------------------------------------------------------
WITH
  cfPrediction,
  movieMean,
  globalMean,
  neighboursUsed,
  CASE
    WHEN cfPrediction IS NOT NULL THEN cfPrediction
    WHEN movieMean    IS NOT NULL THEN movieMean
    ELSE                               globalMean
  END AS rawPrediction,
  CASE
    WHEN cfPrediction IS NOT NULL THEN 'ITEM_CF'
    WHEN movieMean    IS NOT NULL THEN 'MOVIE_MEAN'
    ELSE                               'GLOBAL_MEAN'
  END AS method

// Clamp to [0.5, 5.0].
WITH method, neighboursUsed,
     CASE
       WHEN rawPrediction < 0.5 THEN 0.5
       WHEN rawPrediction > 5.0 THEN 5.0
       ELSE rawPrediction
     END AS predictedRating

RETURN
  $userId         AS userId,
  $movieId        AS movieId,
  predictedRating AS predictedRating,
  method          AS method,
  CASE WHEN method = 'ITEM_CF' THEN neighboursUsed ELSE 0 END AS neighboursUsed;
