// ============================================================
// global_top_rated.cypher
// Cold-Start Fallback — Global Top Rated Movies
//
// HLD §6.5 (Cold-start fallback), §4.5 (XAI payload), §5.3 ($userId
// always from authenticated token), §4.2 (pagination/limit).
// PRD Feature 11 (< 5-rating cold-start path), NFR-1/NFR-2.
//
// DESIGN NOTE: The routing decision (< 5 ratings → use this query)
// is a SERVICE-LAYER business rule in the Python Graph Service.
// This file provides:
//   (A) get_rated_count.cypher  — embedded as a named block below
//       so the service can fetch the user's rating count in one
//       cheap lookup before deciding which query to run.
//   (B) global_top_rated       — the fallback ranking query itself.
//
// ============================================================
// QUERY A — Rating Count Probe
// Purpose: returns the authenticated user's RATED relationship count
//          so the service layer can apply the cold-start branch rule
//          (< 5 → route to Global Top Rated).
//
// Parameters
//   $userId : int — authenticated user (C1 index seek)
//
// Returns
//   ratedCount : int — number of RATED relationships for this user
//
// Performance: single NodeUniqueIndexSeek (C1) + degree count; O(1).
// ============================================================

// QUERY A
MATCH (me:User {userId: $userId})
OPTIONAL MATCH (me)-[:RATED]->(:Movie)
RETURN count(*) AS ratedCount;

// ============================================================
// QUERY B — Global Top Rated
// Purpose: returns globally highest-quality movies by weighted
//          score of average rating * log-scaled rating count,
//          filtered by a minimum rating-count threshold to exclude
//          thinly-rated movies (noise suppression).
//
// Parameters
//   $userId         : int   — authenticated user (for seen-item
//                             exclusion — even cold-start users
//                             should not see their own-rated movies)
//   $minRatingCount : int   — minimum number of ratings a movie
//                             must have to qualify (e.g. 50).
//                             Guards against a movie with one 5-star
//                             rating dominating the list.
//   $limit          : int   — maximum recommendations to return
//                             (max 100, per §4.2 pagination cap)
//
// Scoring formula:
//   bayesianScore = (avgRating * ratingCount + globalMean * $minRatingCount)
//                   / (ratingCount + $minRatingCount)
//   This is a Bayesian average: blends individual movie average with
//   the global mean, weighted by rating volume. Movies with many
//   high ratings score near their true average; thinly-rated movies
//   are pulled toward the global mean.
//
// Normalization: min-max over the candidate set → [0.0, 1.0].
//
// XAI fields returned (HLD §4.5):
//   recType          = 'GLOBAL_TOP_RATED'
//   neighbourCount   = null   (no peer-similarity concept here)
//   sourceMovie      = null   (no seed movie)
//   similaritySignal = 'AGGREGATE_RATING'
//   similarityScore  = null   (HLD §4.5: null for GLOBAL_TOP_RATED)
//   supportingRatingThreshold = null (not applicable)
//   movieId, title, year, avgRating, ratingCount
//
// Performance tactics (NFR-1/NFR-2):
//   1. Opens with NodeUniqueIndexSeek on User.userId (C1) for the
//      seen-item exclusion subgraph.
//   2. Aggregation (count, avg) happens at the Movie level before
//      collecting — no Cartesian expansion.
//   3. minRatingCount filter applied early to prune low-volume movies
//      before scoring.
//   4. Global mean computed in the same pass via a single WITH chain.
//   5. Final LIMIT $limit applied after normalization.
//   6. All XAI fields assembled in one round trip — no second query.
// ============================================================

// QUERY B
// Step 1: Collect seen movie IDs for this user (even cold-start users
//         may have rated 1–4 movies; exclude those from the list).
MATCH (me:User {userId: $userId})
OPTIONAL MATCH (me)-[:RATED]->(seen:Movie)
WITH me, collect(seen.movieId) AS seenIds

// Step 2: Aggregate rating stats per movie, filtering by minRatingCount.
MATCH (m:Movie)<-[r:RATED]-(:User)
WHERE NOT m.movieId IN seenIds
WITH m, seenIds,
     count(r)    AS ratingCount,
     avg(r.rating) AS avgRating
WHERE ratingCount >= $minRatingCount

// Step 3: Compute global mean across qualifying movies in the same pass.
WITH collect({
       movieId:     m.movieId,
       title:       m.title,
       year:        m.year,
       ratingCount: ratingCount,
       avgRating:   avgRating
     }) AS pool

// Step 4: Derive global mean from the qualifying pool.
WITH pool,
     reduce(s = 0.0, x IN pool | s + x.avgRating) / size(pool) AS globalMean,
     toFloat(size(pool))                                         AS poolSize

// Guard: if pool is empty (degenerate edge case), return nothing rather than error.
WHERE poolSize > 0

// Step 5: Compute Bayesian-averaged score for each movie.
UNWIND pool AS p
WITH p, globalMean,
     (p.avgRating * p.ratingCount + globalMean * 50.0)
       / (p.ratingCount + 50.0)                          AS bayesScore

// Step 6: Collect for min-max normalization.
WITH collect({
       movieId:     p.movieId,
       title:       p.title,
       year:        p.year,
       ratingCount: p.ratingCount,
       avgRating:   p.avgRating,
       bayesScore:  bayesScore
     }) AS scored

WITH scored,
     reduce(mn = 1.0e18, x IN scored | CASE WHEN x.bayesScore < mn THEN x.bayesScore ELSE mn END) AS minRaw,
     reduce(mx = 0.0,    x IN scored | CASE WHEN x.bayesScore > mx THEN x.bayesScore ELSE mx END) AS maxRaw

// Step 7: Unwind and normalize.
UNWIND scored AS s
WITH s,
     CASE
       WHEN maxRaw = minRaw THEN 0.0
       ELSE (s.bayesScore - minRaw) / (maxRaw - minRaw)
     END AS normScore

// Step 8: Return top $limit with full XAI payload (HLD §4.5).
RETURN
  s.movieId                    AS movieId,
  s.title                      AS title,
  s.year                       AS year,
  s.avgRating                  AS avgRating,
  s.ratingCount                AS ratingCount,
  normScore                    AS similarityScore,
  'GLOBAL_TOP_RATED'           AS recType,
  'AGGREGATE_RATING'           AS similaritySignal,
  null                         AS neighbourCount,
  null                         AS sourceMovie,
  null                         AS supportingRatingThreshold
ORDER BY normScore DESC
LIMIT $limit;
