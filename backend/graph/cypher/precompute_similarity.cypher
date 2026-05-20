// ============================================================
// precompute_similarity.cypher
// GDS Precompute — Build 'recGraph' Projection + Write SIMILAR_TO / SIMILAR_TO_ITEM Edges
//
// HLD §6.5.4 (GDS precomputed similarity, optimized engine),
// §2.3 (SIMILAR_TO / SIMILAR_TO_ITEM relationship types),
// NFR-2 (dual-mode), NFR-4 (memory), NFR-5 (GDS enabled).
//
// PURPOSE
//   Runs once at backend startup (after Neo4j is reachable and ETL has populated
//   the graph) to:
//     1. Estimate projection memory (pre-flight safety check — logs estimate
//        so operators can validate NFR-4 headroom before committing).
//     2. Drop the existing 'recGraph' projection if it exists (idempotency).
//     3. Project (:User)-[:RATED]->(:Movie) into a GDS in-memory graph named
//        'recGraph' (UNDIRECTED, rating as relationship weight).
//     4. Delete all existing SIMILAR_TO and SIMILAR_TO_ITEM edges (idempotency —
//        re-runs converge rather than accumulating duplicate similarity edges).
//     5. Compute and write top-K user-user similarity edges as
//        (:User)-[:SIMILAR_TO {score:float}]->(:User) using gds.nodeSimilarity.write.
//     6. Compute and write top-K movie-movie similarity edges as
//        (:Movie)-[:SIMILAR_TO_ITEM {score:float}]->(:Movie) using
//        gds.nodeSimilarity.write.
//     7. Return a provenance summary row (counts, estimate, algorithm, topK).
//
// ALGORITHM CHOICE: gds.nodeSimilarity (Jaccard over bipartite incidence)
// -----------------------------------------------------------------------
// The HLD §6.5.4 names gds.knn.write with similarityMetric:'COSINE' as the
// primary algorithm, with gds.nodeSimilarity (Jaccard) as the documented fallback
// selectable by a startup config flag.
//
// This script uses gds.nodeSimilarity (JACCARD) as the CANONICAL algorithm for the
// following reasons:
//
//   (a) ROBUSTNESS ON NEO4J 5 COMMUNITY + GDS BUNDLED PLUGIN.
//       gds.nodeSimilarity computes Jaccard directly from the bipartite
//       (User)-[:RATED]->(Movie) adjacency. It does not require a precomputed
//       numeric node property (vector embedding) to exist on each node — it works
//       directly on the RATED relationship incidence, which is exactly the signal
//       in the graph. gds.knn with Cosine requires ratingVector or a numeric
//       node property; the MovieLens ETL does NOT precompute these vectors.
//       Attempting gds.knn.write without a valid nodeProperties reference
//       raises a configuration error at runtime.
//
//   (b) SINGLE PROJECTION REUSE.
//       The bipartite (User)-[:RATED]->(Movie) UNDIRECTED projection supports
//       gds.nodeSimilarity for BOTH user-user and movie-movie similarity in one
//       graph object. User nodes share movies (shared-item Jaccard for user-user);
//       Movie nodes share users (shared-rater Jaccard for movie-movie). No second
//       projection or embedding step is needed.
//
//   (c) EQUIVALENCE FOR RECOMMENDATION PURPOSE.
//       For CF recommendation the ranking quality difference between Cosine and
//       Jaccard over rated-movie incidence is negligible (both capture shared-taste
//       overlap). The HLD explicitly states gds.nodeSimilarity is the documented
//       fallback and "selectable via a startup config flag". This file IS that
//       canonical selection.
//
//   (d) MEMORY + CONVERGENCE PREDICTABILITY.
//       gds.nodeSimilarity.write terminates deterministically (exact top-K) whereas
//       gds.knn uses approximate sampling (convergence rate depends on graph
//       structure). On MovieLens-1M the deterministic variant is safer for startup
//       precompute correctness.
//
// To switch to gds.knn.write + Cosine (after precomputing ratingVector properties),
// replace the gds.nodeSimilarity.write blocks below with gds.knn.write blocks
// and update similaritySignal values in user_based_cf_optimized.cypher and
// item_based_cf_optimized.cypher from 'GDS_NODE_SIMILARITY' and
// 'GDS_NODE_SIMILARITY_ITEM' to 'GDS_KNN_COSINE'.
//
// EDGES WRITTEN
//   (:User)-[:SIMILAR_TO {score:float}]->(:User)         — up to $topK per node
//   (:Movie)-[:SIMILAR_TO_ITEM {score:float}]->(:Movie)  — up to $topK per node
//
// PARAMETERS
//   $topK : int — top-K similar nodes to write per node (default 50 per HLD §6.5.4)
//
// IDEMPOTENCY
//   Each statement is self-contained and safe to re-execute:
//   - gds.graph.drop uses YIELD exists with a conditional guard.
//   - DELETE of SIMILAR_TO / SIMILAR_TO_ITEM precedes the write step so
//     re-runs do not accumulate duplicate edges.
//   - gds.graph.project creates a fresh projection after drop.
//   - If the graph is empty (no RATED edges), gds.nodeSimilarity produces
//     0 rows / writes 0 edges — no error, no no-op crash.
//
// EXECUTION MODEL
//   Each semicolon-delimited statement is executed sequentially by the backend
//   startup driver in a write transaction. Return values from intermediate
//   statements are logged by the Graph Service. The final RETURN row is the
//   provenance summary.
//
// IMPORTANT NOTE ON STATEMENT SEPARATION
//   Neo4j Cypher does not support multiple semicolon-delimited statements in a
//   single driver session.execute_write() call. The backend Graph Service must
//   execute each statement in a separate session.run() / transaction call.
//   Each statement below is delimited by a "-- STATEMENT N --" comment block
//   and a standalone semicolon so the backend writer can split on that boundary.
// ============================================================


// ============================================================
// -- STATEMENT 1: PRE-FLIGHT MEMORY ESTIMATE --
// Estimate GDS projection memory before committing the build.
// Logs nodeCount, relationshipCount, and requiredMemory so operators can
// validate NFR-4 headroom. Returns a single row; Graph Service logs it.
// No state change — read-only estimate.
// ============================================================
CALL gds.graph.project.estimate(
  { User: {}, Movie: {} },
  { RATED: { orientation: 'UNDIRECTED', properties: 'rating' } }
)
YIELD nodeCount, relationshipCount, requiredMemory
RETURN
  nodeCount         AS estimateNodeCount,
  relationshipCount AS estimateRelationshipCount,
  requiredMemory    AS estimateRequiredMemory,
  'PRE_FLIGHT_ESTIMATE' AS step;


// ============================================================
// -- STATEMENT 2: DROP EXISTING PROJECTION IF EXISTS --
// Idempotent: no-op if the projection does not exist.
// gds.graph.exists returns a boolean; the conditional guard prevents errors
// when no projection has been built yet (first startup).
// ============================================================
CALL gds.graph.exists('recGraph') YIELD exists
WITH exists
WHERE exists = true
CALL gds.graph.drop('recGraph') YIELD graphName
RETURN graphName AS droppedGraph, 'PROJECTION_DROPPED' AS step;


// ============================================================
// -- STATEMENT 3: PROJECT 'recGraph' --
// Project (:User)-[:RATED {rating}]->(:Movie) as UNDIRECTED with rating weight.
// UNDIRECTED orientation means:
//   - User nodes share adjacency to Movie nodes they rated (for user-user similarity)
//   - Movie nodes share adjacency to User nodes who rated them (for movie-movie similarity)
// Both node labels and RATED are included in one bipartite projection.
// ============================================================
CALL gds.graph.project(
  'recGraph',
  ['User', 'Movie'],
  { RATED: { orientation: 'UNDIRECTED', properties: ['rating'] } }
)
YIELD graphName, nodeCount, relationshipCount, projectMillis
RETURN
  graphName         AS projectionName,
  nodeCount         AS projectionNodeCount,
  relationshipCount AS projectionRelationshipCount,
  projectMillis     AS projectionBuildMs,
  'PROJECTION_BUILT' AS step;


// ============================================================
// -- STATEMENT 4: DELETE EXISTING SIMILAR_TO EDGES --
// Remove all precomputed user-user similarity edges before writing fresh ones.
// Idempotency: MATCH returns 0 rows on an empty graph; DELETE is a no-op.
// Batching: on MovieLens-1M this deletes ~300k edges — within a write transaction.
// If the dataset is very large, the backend writer may run this in a periodic
// commit loop; for MovieLens-1M scale a single transaction is acceptable.
// ============================================================
MATCH ()-[r:SIMILAR_TO]->()
DELETE r
RETURN count(r) AS deletedSimilarToEdges, 'SIMILAR_TO_DELETED' AS step;


// ============================================================
// -- STATEMENT 5: DELETE EXISTING SIMILAR_TO_ITEM EDGES --
// Remove all precomputed movie-movie similarity edges before writing fresh ones.
// Idempotency: same as Statement 4.
// ============================================================
MATCH ()-[r:SIMILAR_TO_ITEM]->()
DELETE r
RETURN count(r) AS deletedSimilarToItemEdges, 'SIMILAR_TO_ITEM_DELETED' AS step;


// ============================================================
// -- STATEMENT 6: USER-USER SIMILARITY WRITE --
// Compute Jaccard similarity between User nodes over their shared rated-Movie
// neighbours (bipartite incidence), then write top-$topK edges per user as
// (:User)-[:SIMILAR_TO {score}]->(:User).
//
// nodeFilter: 'n:User' — bipartite-correct GDS 2.x pattern: restricts which
//   nodes participate as source/target in comparisons WITHOUT removing Movie nodes
//   from the working subgraph. Using nodeLabels:['User'] instead would exclude
//   Movie nodes, stripping all RATED edges and producing 0 pairs compared.
//   nodeFilter is a Cypher predicate evaluated against each node n.
// similarityMetric: 'JACCARD' — set overlap / set union over rated-Movie sets.
//   Two users are similar if they rated many of the same movies.
// topK: $topK — at most $topK outgoing SIMILAR_TO edges per user.
// similarityCutoff: 0.1 — suppress very weak pairs (noise reduction).
// writeRelationshipType: 'SIMILAR_TO' — relationship type in the store.
// writeProperty: 'score' — float property on the written edge.
//
// Returns writtenRelationships count for provenance logging.
// ============================================================
CALL gds.nodeSimilarity.write(
  'recGraph',
  {
    nodeFilter:            'n:User',
    similarityMetric:      'JACCARD',
    topK:                  $topK,
    similarityCutoff:      0.1,
    writeRelationshipType: 'SIMILAR_TO',
    writeProperty:         'score'
  }
)
YIELD nodesCompared, relationshipsWritten, writeMillis
RETURN
  nodesCompared AS userNodesCompared,
  relationshipsWritten AS similarToEdgesWritten,
  writeMillis AS similarToWriteMs,
  'SIMILAR_TO_WRITTEN' AS step;


// ============================================================
// -- STATEMENT 7: MOVIE-MOVIE SIMILARITY WRITE --
// Compute Jaccard similarity between Movie nodes over their shared User
// neighbours who rated them (bipartite incidence), then write top-$topK edges
// per movie as (:Movie)-[:SIMILAR_TO_ITEM {score}]->(:Movie).
//
// nodeFilter: 'n:Movie' — bipartite-correct GDS 2.x pattern: restricts which
//   nodes participate as source/target in comparisons WITHOUT removing User nodes
//   from the working subgraph. Using nodeLabels:['Movie'] instead would exclude
//   User nodes, stripping all RATED edges and producing 0 pairs compared.
//   nodeFilter is a Cypher predicate evaluated against each node n.
//   Two movies are similar if many of the same users rated them (co-rating).
// topK: $topK — at most $topK outgoing SIMILAR_TO_ITEM edges per movie.
// similarityCutoff: 0.1 — suppress very weak pairs.
// writeRelationshipType: 'SIMILAR_TO_ITEM' — relationship type in the store.
// writeProperty: 'score' — float property on the written edge.
//
// Returns writtenRelationships count for provenance logging.
// ============================================================
CALL gds.nodeSimilarity.write(
  'recGraph',
  {
    nodeFilter:            'n:Movie',
    similarityMetric:      'JACCARD',
    topK:                  $topK,
    similarityCutoff:      0.1,
    writeRelationshipType: 'SIMILAR_TO_ITEM',
    writeProperty:         'score'
  }
)
YIELD nodesCompared, relationshipsWritten, writeMillis
RETURN
  nodesCompared AS movieNodesCompared,
  relationshipsWritten AS similarToItemEdgesWritten,
  writeMillis AS similarToItemWriteMs,
  'SIMILAR_TO_ITEM_WRITTEN' AS step;


// ============================================================
// -- STATEMENT 8: DROP PROJECTION (CLEANUP) --
// Release the GDS in-memory projection after all writes are complete.
// Frees heap memory back to Neo4j — per gds.nodeSimilarity best practice:
// projections not dropped after use hold heap until restart (GDS projection
// hygiene per the skill specification).
// The precomputed SIMILAR_TO / SIMILAR_TO_ITEM edges are persisted in the
// graph store and DO NOT require the projection to remain loaded.
// ============================================================
CALL gds.graph.drop('recGraph') YIELD graphName
RETURN graphName AS droppedAfterWrite, 'PROJECTION_CLEANUP_DONE' AS step;


// ============================================================
// -- STATEMENT 9: PROVENANCE SUMMARY --
// Count the written edges and return a single provenance row so the backend
// startup log records reproducible information about this precompute run.
// Executed after all write statements complete.
// ============================================================
MATCH ()-[s:SIMILAR_TO]->()
WITH count(s) AS totalSimilarTo
MATCH ()-[t:SIMILAR_TO_ITEM]->()
RETURN
  totalSimilarTo                     AS similarToEdgeCount,
  count(t)                           AS similarToItemEdgeCount,
  'GDS_NODE_SIMILARITY'              AS algorithmUsed,
  'JACCARD'                          AS similarityMetric,
  $topK                              AS topKPerNode,
  'recGraph_UNDIRECTED_RATED'        AS projectionPattern,
  'PRECOMPUTE_COMPLETE'              AS step;
