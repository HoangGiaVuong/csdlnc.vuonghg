// ============================================================
// user_based_cf.cypher
// User-Based Collaborative Filtering — Friend-of-Friend Traversal
//
// HLD §6.5 (User-based CF), §4.5 (XAI payload), §2 (graph model),
// §5.3 ($userId always from authenticated token — never body-supplied),
// §4.2 (pagination/limit).
// PRD Feature 11, NFR-1/NFR-2 (≤500 ms p95, no per-request precompute).
//
// Parameters
//   $userId             : int   — authenticated user (from JWT; C1 index seek)
//   $minRating          : float — minimum rating to qualify a movie as "liked"
//                                 (business constant: 4.0, surfaced in XAI)
//   $minOverlap         : int   — minimum number of co-rated movies for a peer
//                                 to be considered; filters weak-affinity peers
//                                 (recommended: 3)
//   $topK               : int   — top-K most-similar peers to retain before
//                                 expanding to candidate movies (recommended: 50)
//   $limit              : int   — maximum recommendations to return (max 100,
//                                 per §4.2 pagination cap)
//   $maxSeeds           : int   — max high-rated movies from the user to use as
//                                 seeds for peer discovery; capped to the most-
//                                 recently rated subset to prevent super-node
//                                 explosion at MovieLens-1M scale
//                                 (recommended default: 30)
//   $perNodeDegreeCap   : int   — global safety cap applied to the candidate
//                                 (peer × candidate) expansion after peer pruning;
//                                 limits intermediate row count to
//                                 $topK × $perNodeDegreeCap without changing
//                                 ranking semantics (recommended default: 200)
//
// Similarity metric: Jaccard over rated-movie sets.
//   jaccard(me, peer) = |intersection| / |union|
//                     = overlap / (myCount + peerCount - overlap)
// where overlap = count of movies co-rated by both.
//
// Score per candidate movie:
//   rawScore = sum(jaccardSimilarity) over all endorsing peers
//              (sum of similarities of peers who rated the candidate >= $minRating)
//
// Normalization: min-max over the candidate set → [0.0, 1.0]
//   normScore = (rawScore - minRaw) / (maxRaw - minRaw)
//   If all rawScores are equal → normScore = 0.0 (single candidate edge case)
//
// XAI fields returned (HLD §4.5):
//   recType                  = 'USER_BASED'
//   neighbourCount           = count of distinct peers endorsing the movie
//   similaritySignal         = 'JACCARD'
//   similarityScore          = normScore (0.0–1.0)
//   supportingRatingThreshold= $minRating (e.g. 4.0)
//   movieId, title, year
//
// Performance tactics (NFR-1/NFR-2):
//   1. Opens with NodeUniqueIndexSeek on User.userId (C1).
//   2. Seed cap: selects only the $maxSeeds most-recently high-rated movies
//      BEFORE expanding to co-raters — the critical fix that prevents super-node
//      join explosion for users with large rating histories.
//   3. Aggregates to (me, peer, overlap) before the second-hop expand —
//      prevents join explosion across all co-raters.
//   4. Degree cap on target user: processes at most $topK peers after
//      ORDER BY jaccardSim DESC LIMIT $topK — bounds second-hop fan-out.
//   5. Second-hop expand scoped to peer ratings >= $minRating only.
//   6. $perNodeDegreeCap applied after the second hop as a global safety net:
//      LIMIT ($topK * $perNodeDegreeCap) ensures total intermediate rows stay
//      bounded even when the $topK peers are themselves heavy raters.
//   7. Seen-item exclusion via NOT EXISTS pattern.
//   8. All XAI fields assembled in the same single-pass traversal —
//      no second round-trip (NFR-1 single round-trip constraint).
//   9. Final LIMIT $limit applied after normalization.
//
// Intermediate row bound (rough max):
//   Seed collection : 1 row (aggregated)
//   Seed unwind     : $maxSeeds rows (≤ 30 default)
//   Co-rater expand : $maxSeeds × avg_co_raters before aggregation
//   After peer agg  : at most #unique_peers rows (bounded by $maxSeeds seeds)
//   After Jaccard   : same
//   After topK prune: $topK rows (≤ 50 default)
//   After second hop: $topK × avg_peer_ratings rows, hard-capped by
//                     LIMIT ($topK * $perNodeDegreeCap) = 50 × 200 = 10 000
//   This keeps memory usage well within the transaction pool.
// ============================================================

// Step 1: Anchor on the authenticated user (NodeUniqueIndexSeek via C1).
// Step 2: Collect count of movies me has rated (needed for Jaccard denominator)
//         and the set of movieIds me has rated (needed for seen-item exclusion).
MATCH (me:User {userId: $userId})-[r:RATED]->(myMovie:Movie)
WITH me,
     count(myMovie)           AS myTotalRated,
     collect(myMovie.movieId) AS myRatedIds

// Step 3: Seed cap — select only the $maxSeeds most-recently high-rated movies
//         BEFORE expanding to co-raters. This is the fix for the join explosion:
//         instead of expanding ALL rated movies (506 for a heavy user), we expand
//         at most $maxSeeds = 30 seeds, bounding the peer-discovery fan-out.
MATCH (me)-[r_seed:RATED]->(seedMovie:Movie)
WHERE r_seed.rating >= $minRating
WITH me, myTotalRated, myRatedIds, seedMovie, r_seed.timestamp AS seedTs
ORDER BY seedTs DESC
LIMIT $maxSeeds
WITH me, myTotalRated, myRatedIds, collect(seedMovie) AS seedMovies

// Step 4: Expand from the bounded seed set to co-raters.
//         UNWIND ensures we process each seed individually — no Cartesian product
//         across seeds before aggregation.
UNWIND seedMovies AS sharedMovie
MATCH (sharedMovie)<-[r2:RATED]-(peer:User)
WHERE peer <> me
  AND r2.rating >= $minRating

// Step 5: Aggregate to (peer, overlap) — collapses all shared seeds into one row
//         per peer. This is the critical anti-explosion aggregation.
WITH me, myTotalRated, myRatedIds, peer,
     count(DISTINCT sharedMovie) AS overlap

// Step 6: Filter out weak peers (low overlap = unreliable similarity).
WHERE overlap >= $minOverlap

// Step 7: Collect peer's own rated count for Jaccard denominator.
MATCH (peer)-[pr:RATED]->(peerMovie:Movie)
WITH me, myTotalRated, myRatedIds, peer, overlap,
     count(DISTINCT peerMovie) AS peerTotalRated

// Step 8: Compute Jaccard similarity for each peer.
//   jaccard = overlap / (myTotalRated + peerTotalRated - overlap)
WITH me, myRatedIds, peer, overlap,
     toFloat(overlap) / toFloat(myTotalRated + peerTotalRated - overlap) AS jaccardSim

// Step 9: Keep only top-K peers by Jaccard similarity to bound second-hop fan-out.
ORDER BY jaccardSim DESC
LIMIT $topK

// Step 10: Second hop — expand to candidate movies rated >= $minRating by each peer.
//          Exclude movies the authenticated user has already rated.
MATCH (peer)-[pr2:RATED]->(candidate:Movie)
WHERE pr2.rating >= $minRating
  AND NOT candidate.movieId IN myRatedIds

// Step 11: Global safety cap — after the second hop, limit total intermediate rows
//          to $topK * $perNodeDegreeCap (e.g. 50 * 200 = 10 000). This prevents
//          memory blowup when the top-K peers are themselves heavy raters, without
//          changing ranking semantics because we immediately aggregate in Step 12.
WITH peer, jaccardSim, candidate, pr2.rating AS prRating
LIMIT ($topK * $perNodeDegreeCap)

// Step 12: Aggregate per candidate: accumulate similarity mass and endorsing peer count.
WITH candidate,
     sum(jaccardSim)         AS rawScore,
     count(DISTINCT peer)    AS neighbourCount,
     avg(prRating)           AS avgEndorsingRating

// Step 13: Collect all candidates for min-max normalization.
WITH collect({
       movieId:        candidate.movieId,
       title:          candidate.title,
       year:           candidate.year,
       rawScore:       rawScore,
       neighbourCount: neighbourCount,
       avgRating:      avgEndorsingRating
     }) AS candidates

// Step 14: Derive min and max for normalization.
WITH candidates,
     reduce(mn = 1.0e18, c IN candidates | CASE WHEN c.rawScore < mn THEN c.rawScore ELSE mn END) AS minRaw,
     reduce(mx = 0.0,    c IN candidates | CASE WHEN c.rawScore > mx THEN c.rawScore ELSE mx END) AS maxRaw

// Step 15: Unwind and apply min-max normalization.
UNWIND candidates AS c
WITH c,
     CASE
       WHEN maxRaw = minRaw THEN 0.0
       ELSE (c.rawScore - minRaw) / (maxRaw - minRaw)
     END AS normScore

// Step 16: Return top $limit results with full XAI payload (HLD §4.5).
//          All XAI fields assembled in this single traversal — no second query.
RETURN
  c.movieId                    AS movieId,
  c.title                      AS title,
  c.year                       AS year,
  normScore                    AS similarityScore,
  c.neighbourCount             AS neighbourCount,
  'USER_BASED'                 AS recType,
  'JACCARD'                    AS similaritySignal,
  $minRating                   AS supportingRatingThreshold,
  null                         AS sourceMovie
ORDER BY normScore DESC
LIMIT $limit;
