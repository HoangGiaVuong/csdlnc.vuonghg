---
name: neo4j-gds-algorithms
description: Neo4j GDS algorithm reference for recommendations. Load before running similarity, embedding, or community-detection procedures — algorithm selection, stream/write modes, KNN/Node Similarity, FastRP, Louvain, and projection hygiene.
user-invocable: false
---

## Purpose

This skill specifies which Graph Data Science algorithms to use for recommendation similarity and how to invoke them correctly. It assumes an in-memory projection prepared by `neo4j-gds-preparation` and produces similarity scores consumed by `recommendation-ranking-optimization`.

---

## Algorithm Selection

| Goal | Algorithm | Why |
|---|---|---|
| Ratings-based user/movie similarity | **Node Similarity** / **KNN** (Cosine) | Cosine respects rating magnitude |
| Binary overlap (shared tags/genres) | Node Similarity (**Jaccard**) | Set overlap, ignores weight |
| Latent links between distant nodes | **FastRP** embeddings + KNN | Finds non-explicit affinity |
| User clustering / cold-start tribes | **Louvain** / Label Propagation | Groups users into interest communities |

Use Cosine for the primary ratings similarity; reserve FastRP/Louvain for latent discovery and cold-start fallback.

---

## Execution Modes

| Mode | Effect | Use |
|---|---|---|
| `.stream` | Returns rows, writes nothing | Real-time scoring feeding a Cypher rank query |
| `.write` | Persists result to the store | Batch precompute of `:SIMILAR_TO` edges |
| `.mutate` | Writes to the in-memory projection | Chaining algorithms (embedding → KNN) |
| `.estimate` | Memory only | Pre-flight safety check |

Prefer `.stream` for request-time recommendations; use `.write` only for periodic precomputation.

---

## KNN over Cosine (primary path)

```cypher
CALL gds.knn.stream('recGraph', {
  nodeLabels: ['User'],
  topK: $k,
  similarityCutoff: 0.1,
  nodeProperties: ['ratingVector']      // or use Node Similarity over RATED directly
})
YIELD node1, node2, similarity
WITH gds.util.asNode(node1) AS u1,
     gds.util.asNode(node2) AS u2, similarity
WHERE u1.userId = $userId
RETURN u2.userId AS peerId, similarity
ORDER BY similarity DESC
LIMIT $k;
```

Node Similarity over the `RATED` bipartite graph is the alternative when no precomputed vector exists:

```cypher
CALL gds.nodeSimilarity.stream('recGraph', { topK: $k, similarityMetric: 'COSINE' })
YIELD node1, node2, similarity ...
```

---

## FastRP + Louvain (latent / cold-start)

```cypher
CALL gds.fastRP.mutate('recGraph',
  { embeddingDimension: 128, mutateProperty: 'embedding', relationshipWeightProperty: 'rating' });

CALL gds.louvain.stream('recGraph')
YIELD nodeId, communityId
RETURN gds.util.asNode(nodeId).userId AS userId, communityId;
```

Louvain communities give a "users like you" pool when the target has too few ratings for reliable Cosine similarity.

---

## Projection Hygiene

1. `gds.graph.exists` → drop stale → project fresh (per `neo4j-gds-preparation`).
2. Run `.estimate` before heavy `.write`/`.mutate` operations.
3. Always `gds.graph.drop('recGraph')` after the final algorithm — leaked projections hold heap until restart.

---

## Hybrid Use

GDS similarity is a **score input**, not the final answer. Stream GDS similarity, then apply real-time Cypher filters (seen-item exclusion, genre, recency) before final ranking. Never return raw GDS output directly to the backend.

---

## Boundaries

- Implement only algorithm invocation and result streaming — projection lifecycle is `neo4j-gds-preparation`'s; final ranking is `recommendation-ranking-optimization`'s.
- Memory is estimated before any heavy write/mutate.
- Projections are dropped after use.
- GDS scores are combined with Cypher filters; never surfaced unranked.
