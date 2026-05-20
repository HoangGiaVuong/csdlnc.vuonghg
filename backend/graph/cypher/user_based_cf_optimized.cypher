// ============================================================
// user_based_cf_optimized.cypher
// OPTIMIZED User-Based Collaborative Filtering — Precomputed SIMILAR_TO Edges
//
// HLD §6.5.4 (OPTIMIZED engine, GDS-precomputed similarity),
// §6.5.5 (engine toggle — this file is the 'optimized' path for user-based),
// §4.5 (XAI payload — IDENTICAL contract to user_based_cf.cypher RETURN schema),
// NFR-1 (≤500ms p95 target — this engine is the NFR-1 responsible path),
// NFR-2 (dual-mode — baseline and optimized return identical envelopes).
//
// PURPOSE
//   User-based recommendation using precomputed (:User)-[:SIMILAR_TO {score}]->(:User)
//   edges written by precompute_similarity.cypher at backend startup. Replaces the
//   multi-hop on-demand Jaccard computation of user_based_cf.cypher with a single
//   bounded traversal of top-K precomputed similarity edges.
//
//   The response envelope and §4.5 XAI payload are IDENTICAL to user_based_cf.cypher.
//   The two queries are contract-preserving — the backend service layer routes between
//   them based on the ?engine= query parameter (§6.5.5) without changing the response
//   shape.
//
// ALGORITHM
//   1. Anchor (me:User {userId:$userId}) via C1 (NodeUniqueIndexSeek — O(1)).
//   2. Collect me's rated movie IDs for seen-item exclusion (one traversal).
//   3. Walk me-[:SIMILAR_TO]->(neighbour:User): read precomputed top-K similarity
//      edges. No multi-hop expansion, no on-demand Jaccard computation.
//   4. For each neighbour, MATCH movies they rated >= $minRating that me has NOT
//      rated. Aggregate rawScore = SUM(s.score * r.rating) per candidate movie;
//      also count distinct contributing neighbours (neighbourCount for XAI).
//   5. Min-max normalize rawScore to similarityScore [0,1] over the candidate set.
//   6. Return top $limit movies with full §4.5 XAI payload.
//
// RETURN columns — IDENTICAL to user_based_cf.cypher (contract-preserving)
//   movieId                    : int
//   title                      : string
//   year                       : int
//   similarityScore            : float 0.0–1.0  (min-max normalised rawScore)
//   neighbourCount             : int             (distinct endorsing neighbours)
//   recType                    : string          always 'USER_BASED'
//   similaritySignal           : string          'GDS_NODE_SIMILARITY'
//   supportingRatingThreshold  : float           echo of $minRating
//   sourceMovie                : null            always null for user-based
//
// similaritySignal value: 'GDS_NODE_SIMILARITY'
//   This matches the algorithm used in precompute_similarity.cypher
//   (gds.nodeSimilarity, Jaccard over bipartite RATED incidence).
//   If the precompute script is switched to gds.knn.write (Cosine), update
//   this value to 'GDS_KNN_COSINE' here and in README.md.
//   The XAI envelope surfaces this string so the frontend can display the
//   signal name; changing it requires a coordinated update in both files.
//
// PARAMETERS
//   $userId    : int   — authenticated user (from JWT; C1 anchor seek)
//   $minRating : float — minimum rating to qualify a peer's endorsement (e.g. 4.0)
//   $limit     : int   — maximum recommendations to return (max 100, HLD §4.2)
//
// PERFORMANCE EXPECTATION (NFR-1: ≤500ms p95)
//   This is a single anchor seek + one hop over precomputed top-K SIMILAR_TO edges +
//   one hop to candidate movies. There is NO multi-hop expansion, no on-demand
//   similarity computation, and no GDS call at request time.
//   Expected cost profile:
//     - SIMILAR_TO walk: at most topK_precompute (50) edges per user — O(K).
//     - Candidate expand: K neighbours × their rated-movie degree, bounded by
//       the NOT EXISTS{} exclusion and the minRating filter. At MovieLens-1M
//       with K=50 this is typically O(50 × avg_peer_ratings_above_threshold).
//     - A LIMIT on the SIMILAR_TO walk (top-$limit or a configurable $neighbourCap)
//       can be added if p95 still exceeds budget after profiling. Omitted here
//       to preserve maximum recall; the precomputed topK=50 already bounds the walk.
//   All of user_based_cf.cypher's multi-hop peer-discovery expansion is eliminated.
//   The ≤500ms p95 goal (NFR-1) is achievable via this bounded traversal.
// ============================================================

// -------------------------------------------------------
// STEP 1: Anchor on the authenticated user (NodeUniqueIndexSeek via C1).
//         Collect seen movie IDs for exclusion in one traversal.
//         Uses the same pattern as user_based_cf.cypher for consistency.
// -------------------------------------------------------
MATCH (me:User {userId: $userId})
OPTIONAL MATCH (me)-[:RATED]->(seenMovie:Movie)
WITH me,
     collect(seenMovie.movieId) AS seenIds

// -------------------------------------------------------
// STEP 2: Walk precomputed SIMILAR_TO edges.
//         Each (me)-[:SIMILAR_TO {score}]->(neighbour) edge was written by
//         gds.nodeSimilarity.write at startup — score is Jaccard similarity
//         over the bipartite RATED incidence, in [0,1].
//         No Jaccard formula required at request time.
// -------------------------------------------------------
MATCH (me)-[s:SIMILAR_TO]->(neighbour:User)

// -------------------------------------------------------
// STEP 3: For each precomputed neighbour, expand to their highly-rated movies
//         that me has not yet seen.
//         NOT candidate.movieId IN seenIds: seen-item exclusion (set collected once).
//         r.rating >= $minRating: only high-quality endorsements contribute.
// -------------------------------------------------------
MATCH (neighbour)-[r:RATED]->(candidate:Movie)
WHERE r.rating >= $minRating
  AND NOT candidate.movieId IN seenIds

// -------------------------------------------------------
// STEP 4: Aggregate per candidate movie.
//         rawScore = SUM(s.score * r.rating) — GDS similarity-weighted peer rating.
//         neighbourCount = count of distinct peers endorsing this candidate.
//         This is the weighted-affinity aggregation from HLD §6.5.4.
// -------------------------------------------------------
WITH candidate,
     sum(s.score * r.rating) AS rawScore,
     count(DISTINCT neighbour) AS neighbourCount

// -------------------------------------------------------
// STEP 5: Collect all candidates for min-max normalization.
//         Matches the normalization block in user_based_cf.cypher.
// -------------------------------------------------------
WITH collect({
       movieId:        candidate.movieId,
       title:          candidate.title,
       year:           candidate.year,
       rawScore:       rawScore,
       neighbourCount: neighbourCount
     }) AS candidates

// Guard: return nothing if no candidates found (no precomputed neighbours or
// all neighbours' high-rated movies are already seen by me).
WHERE size(candidates) > 0

// -------------------------------------------------------
// STEP 6: Compute min and max for normalization.
// -------------------------------------------------------
WITH candidates,
     reduce(mn = 1.0e18, c IN candidates | CASE WHEN c.rawScore < mn THEN c.rawScore ELSE mn END) AS minRaw,
     reduce(mx = 0.0,    c IN candidates | CASE WHEN c.rawScore > mx THEN c.rawScore ELSE mx END) AS maxRaw

// -------------------------------------------------------
// STEP 7: Unwind and apply min-max normalization → [0.0, 1.0].
//         Identical to user_based_cf.cypher normalization block.
// -------------------------------------------------------
UNWIND candidates AS c
WITH c,
     CASE
       WHEN maxRaw = minRaw THEN 0.0
       ELSE (c.rawScore - minRaw) / (maxRaw - minRaw)
     END AS normScore

// -------------------------------------------------------
// STEP 8: Return top $limit with full §4.5 XAI payload.
//         RETURN columns are IDENTICAL to user_based_cf.cypher — same field
//         names, same types, same ordering. Engine toggle is contract-preserving.
//
//         similaritySignal = 'GDS_NODE_SIMILARITY' — reports the precompute
//         algorithm (gds.nodeSimilarity, Jaccard). Update to 'GDS_KNN_COSINE'
//         if precompute_similarity.cypher is switched to gds.knn.write.
// -------------------------------------------------------
RETURN
  c.movieId                    AS movieId,
  c.title                      AS title,
  c.year                       AS year,
  normScore                    AS similarityScore,
  c.neighbourCount             AS neighbourCount,
  'USER_BASED'                 AS recType,
  'GDS_NODE_SIMILARITY'        AS similaritySignal,
  $minRating                   AS supportingRatingThreshold,
  null                         AS sourceMovie
ORDER BY normScore DESC
LIMIT $limit;
