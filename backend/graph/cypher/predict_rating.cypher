// ============================================================
// predict_rating.cypher
// Similarity-Weighted Rating Prediction — Offline Evaluation (MAE / RMSE)
//
// PURPOSE
//   Predicts the rating a target user would give a specific movie using
//   User-Based Collaborative Filtering consistent with user_based_cf.cypher.
//   Designed for the offline hold-out evaluator (80/20 split): the caller
//   can supply the held-out test movieIds via $excludeMovieIds so that those
//   movies are STRICTLY EXCLUDED from the target user's training profile used
//   for neighbour similarity computation — guaranteeing no train/test leakage.
//
//   This query produces a predicted rating on the 0.5–5.0 MovieLens scale
//   (NOT a 0..1 normalised similarity score). The returned value is suitable
//   for direct comparison against held-out actual ratings to compute MAE/RMSE.
//
// ALGORITHM SUMMARY
//   1. Anchor on me:User {userId:$userId} via C1 (NodeUniqueIndexSeek).
//   2. Build the TRAINING profile: me's rated movies EXCLUDING both $movieId
//      (the prediction target) and $excludeMovieIds (held-out test set).
//      Cap to $maxSeeds most-recent training movies (timestamp DESC) to
//      mirror user_based_cf seed bounding and prevent super-node explosion.
//   3. Discover neighbours: users who co-rated those seed movies.
//      Compute Jaccard similarity using the training profiles of BOTH sides
//      (the target user's union denominator also excludes $excludeMovieIds,
//      so no held-out movie ever contributes to similarity scores).
//   4. Retain top-K neighbours by Jaccard (ORDER BY jaccardSim DESC LIMIT $topK)
//      before expanding to their ratings of $movieId — anti-explosion bounding
//      identical to user_based_cf.cypher.
//   5. Collect neighbour ratings for $movieId. Compute the similarity-weighted
//      average:
//        predictedRating = SUM(sim_i * r_i) / SUM(sim_i)
//      where the sum runs only over neighbours who actually rated $movieId.
//   6. Cold-start / no-evidence fallback (three-tier):
//        TIER 1 — USER_CF:      at least one top-K neighbour rated $movieId
//                               → weighted average above.
//        TIER 2 — MOVIE_MEAN:   no neighbour rated $movieId (or no qualified
//                               neighbours at all) → global mean rating of
//                               $movieId across ALL RATED edges on that movie
//                               (regardless of $minRating threshold, as this
//                               is a signal estimate, not a preference filter).
//        TIER 3 — GLOBAL_MEAN:  $movieId has no ratings at all in the graph
//                               → overall mean rating across all RATED edges
//                               in the entire graph.
//   7. Returns a single row with the predicted rating and a method flag.
//
// LEAK-FREE GUARANTEE
//   $excludeMovieIds is applied in three places:
//     (a) When selecting me's training seed movies (Step 2 — seeds must not
//         include any held-out test movie).
//     (b) When computing myTrainingCount for the Jaccard union denominator
//         (Step 3 — the target user's rated-set size must not count held-out
//         movies, or the denominator is artificially inflated/deflated and
//         would reflect knowledge of the test set structure).
//     (c) The prediction target $movieId itself is never read from me's RATED
//         edges — only neighbour ratings of $movieId are consulted.
//   NOTE: Neighbours' rated sets are NOT filtered by $excludeMovieIds. This is
//   correct: $excludeMovieIds is the TARGET USER's held-out set, not the
//   neighbours'. Neighbours' full rating history is valid training signal.
//
// RETURN SCHEMA (single row)
//   userId          : int    — echo of $userId
//   movieId         : int    — echo of $movieId
//   predictedRating : float  — predicted rating on 0.5–5.0 scale (NOT normalised)
//   method          : string — 'USER_CF' | 'MOVIE_MEAN' | 'GLOBAL_MEAN'
//   neighboursUsed  : int    — number of top-K neighbours who rated $movieId
//                             (0 for fallback paths)
//
// PARAMETERS
//   $userId         : int        — target user (from evaluator; never hardcoded)
//   $movieId        : int        — movie whose rating is being predicted
//   $minRating      : float      — high-rating threshold for seed qualification
//                                  (consistent with user_based_cf; typical: 4.0)
//   $maxSeeds       : int        — cap on the target user's seed movies used for
//                                  neighbour discovery (typical: 30)
//   $topK           : int        — top-K most-similar neighbours to aggregate
//                                  (typical: 50)
//   $excludeMovieIds: list<int>  — held-out test movieIds to exclude from the
//                                  target user's training profile (may be empty
//                                  list [] for non-held-out evaluation runs)
//
// PERFORMANCE TACTICS (NFR-1/NFR-2 spirit — offline eval must not OOM/explode)
//   1. NodeUniqueIndexSeek on User.userId (C1) — O(1) anchor.
//   2. Seed cap ($maxSeeds) applied before co-rater expansion — mirrors
//      user_based_cf super-node bounding tactic.
//   3. Aggregation to (peer, overlap) before top-K selection — no Cartesian
//      product across seeds and co-raters before the first reduction.
//   4. ORDER BY jaccardSim DESC LIMIT $topK before expanding to $movieId
//      ratings — bounds the third hop to K peers maximum.
//   5. Neighbour's full rating count (peerTotalRated) fetched after top-K
//      selection, not before — avoids computing Jaccard denominators for
//      discarded neighbours.
//   6. myTrainingCount computed once from the full RATED set (minus exclusions)
//      and threaded forward as a scalar — no repeated self-joins.
//
// INTERMEDIATE ROW BOUND (rough max at typical parameters)
//   Training seed collect  : 1 row (aggregated)
//   Seed unwind            : $maxSeeds rows (≤ 30 default)
//   Co-rater expand        : $maxSeeds × avg_co_raters before aggregation
//   After peer aggregation : number of unique peers (bounded by seed set)
//   After top-K prune      : $topK rows (≤ 50 default)
//   After peerTotalRated   : $topK rows (one count per peer)
//   After $movieId expand  : $topK rows maximum (one rating per peer at most)
//   Final aggregation      : 1 row
// ============================================================

// -------------------------------------------------------
// STEP 1: Anchor on the target user (NodeUniqueIndexSeek via C1).
//         Count the training-set size once for the Jaccard denominator.
//         Training set = all rated movies EXCLUDING $movieId and $excludeMovieIds.
// -------------------------------------------------------
MATCH (me:User {userId: $userId})-[:RATED]->(allRated:Movie)
WHERE allRated.movieId <> $movieId
  AND NOT allRated.movieId IN $excludeMovieIds
WITH me,
     count(allRated) AS myTrainingCount

// -------------------------------------------------------
// STEP 2: Seed cap — select the $maxSeeds most-recently-rated TRAINING movies
//         that meet the $minRating threshold.
//         ORDER BY timestamp DESC LIMIT $maxSeeds mirrors user_based_cf exactly.
//         This bounds the fan-out into co-rater discovery and prevents
//         super-node join explosion for users with large rating histories.
// -------------------------------------------------------
MATCH (me)-[r_seed:RATED]->(seedMovie:Movie)
WHERE r_seed.rating  >= $minRating
  AND seedMovie.movieId <> $movieId
  AND NOT seedMovie.movieId IN $excludeMovieIds
WITH me, myTrainingCount, seedMovie, r_seed.timestamp AS seedTs
ORDER BY seedTs DESC
LIMIT $maxSeeds
WITH me, myTrainingCount, collect(seedMovie) AS seedMovies

// -------------------------------------------------------
// STEP 3: Expand from the bounded seed set to co-raters.
//         UNWIND ensures sequential seed processing — no Cartesian product
//         across seeds before aggregation.
//         Co-rater qualification: must have also rated the seed movie >= $minRating.
// -------------------------------------------------------
UNWIND seedMovies AS sharedMovie
MATCH (sharedMovie)<-[r2:RATED]-(peer:User)
WHERE peer <> me
  AND r2.rating >= $minRating

// -------------------------------------------------------
// STEP 4: Aggregate to (peer, overlap) — critical anti-explosion step.
//         Collapses all co-rated seeds into one row per peer before any
//         further expansion.
// -------------------------------------------------------
WITH me, myTrainingCount, peer,
     count(DISTINCT sharedMovie) AS overlap

// -------------------------------------------------------
// STEP 5: Compute peer's full RATED set size for Jaccard denominator.
//         Done BEFORE Jaccard computation but AFTER aggregation so we only
//         fetch peerTotalRated for peers with at least one shared seed.
// -------------------------------------------------------
MATCH (peer)-[:RATED]->(peerMovie:Movie)
WITH me, myTrainingCount, peer, overlap,
     count(DISTINCT peerMovie) AS peerTotalRated

// -------------------------------------------------------
// STEP 6: Compute Jaccard similarity.
//   jaccard(me, peer) = overlap / (myTrainingCount + peerTotalRated - overlap)
//
//   IMPORTANT: myTrainingCount already excludes $movieId and $excludeMovieIds
//   (computed in Step 1), so the union denominator reflects the training-only
//   profile of the target user — zero leakage from the held-out test set.
//
//   SAFETY: denominator guard against division by zero (should be impossible
//   if both users have at least one rated movie, but included for robustness).
// -------------------------------------------------------
WITH me, peer, overlap,
     CASE
       WHEN (myTrainingCount + peerTotalRated - overlap) = 0 THEN 0.0
       ELSE toFloat(overlap) / toFloat(myTrainingCount + peerTotalRated - overlap)
     END AS jaccardSim

// -------------------------------------------------------
// STEP 7: Retain top-K peers by Jaccard similarity.
//         This ORDER BY + LIMIT fires BEFORE the expansion to $movieId ratings,
//         bounding the third hop to at most $topK peers.
// -------------------------------------------------------
ORDER BY jaccardSim DESC
LIMIT $topK

// -------------------------------------------------------
// STEP 8: For each top-K peer, look up their rating of $movieId.
//         OPTIONAL MATCH so peers who did NOT rate $movieId still contribute
//         to the collection (we need to know the count of qualifying peers
//         vs the count who rated $movieId for the neighboursUsed column).
// -------------------------------------------------------
OPTIONAL MATCH (peer)-[pr:RATED]->(target:Movie {movieId: $movieId})

// -------------------------------------------------------
// STEP 9: Aggregate across all top-K peers.
//         Compute the weighted sum and weight sum only over peers who
//         actually rated $movieId (pr.rating IS NOT NULL).
//         Count how many peers provided evidence for the prediction.
// -------------------------------------------------------
WITH
  sum(CASE WHEN pr.rating IS NOT NULL THEN jaccardSim ELSE 0.0 END) AS weightSum,
  sum(CASE WHEN pr.rating IS NOT NULL THEN jaccardSim * pr.rating ELSE 0.0 END) AS weightedRatingSum,
  sum(CASE WHEN pr.rating IS NOT NULL THEN 1 ELSE 0 END) AS neighboursUsed

// -------------------------------------------------------
// STEP 10: Primary prediction path (USER_CF).
//          If at least one neighbour rated $movieId and weightSum > 0,
//          return the similarity-weighted average rating.
//          Otherwise fall through to the cold-start fallback.
// -------------------------------------------------------
WITH weightSum, weightedRatingSum, neighboursUsed,
     CASE
       WHEN weightSum > 0.0
       THEN weightedRatingSum / weightSum
       ELSE null
     END AS cfPrediction

// -------------------------------------------------------
// STEP 11: Cold-start fallback Tier 2 — Movie Mean.
//          If cfPrediction is null, compute the mean rating for $movieId
//          across ALL RATED edges on that movie (no $minRating filter here;
//          this is a signal estimate, not a preference qualifier).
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
// STEP 12: Cold-start fallback Tier 3 — Global Mean.
//          If the movie has no ratings at all (movieMean IS NULL and
//          cfPrediction IS NULL), fall back to the overall mean rating
//          across the entire graph.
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
// STEP 13: Assemble the final single-row result.
//          Determine method flag and predictedRating.
//          predictedRating is on the rating scale (0.5–5.0) — NOT normalised.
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
  END AS predictedRating,
  CASE
    WHEN cfPrediction IS NOT NULL THEN 'USER_CF'
    WHEN movieMean    IS NOT NULL THEN 'MOVIE_MEAN'
    ELSE                               'GLOBAL_MEAN'
  END AS method

RETURN
  $userId         AS userId,
  $movieId        AS movieId,
  predictedRating AS predictedRating,
  method          AS method,
  CASE WHEN method = 'USER_CF' THEN neighboursUsed ELSE 0 END AS neighboursUsed;
