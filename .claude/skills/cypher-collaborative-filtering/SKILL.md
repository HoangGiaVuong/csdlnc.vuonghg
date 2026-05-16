---
name: cypher-collaborative-filtering
description: Pure-Cypher collaborative filtering reference. Load before writing user-based or item-based recommendation traversals — the FoF pattern, seen-item exclusion, weighted scoring, KNN pruning, and join-explosion avoidance.
user-invocable: false
---

## Purpose

This skill specifies how to implement User-Based and Item-Based Collaborative Filtering as pure Cypher traversals, exploiting Neo4j's index-free adjacency for real-time recommendations. It defines the canonical query shapes, the weighted scoring formula, and the pruning required to keep multi-hop queries fast. It feeds normalised scores to `recommendation-ranking-optimization`.

---

## User-Based CF — Friend-of-Friend Pattern

Find peers who rate like the target user, then recommend their highly-rated movies the target hasn't seen:

```cypher
MATCH (target:User {userId: $userId})-[r1:RATED]->(m:Movie)<-[r2:RATED]-(peer:User)
WHERE target <> peer
  AND r1.rating >= $minRating AND r2.rating >= $minRating          // path pruning
WITH target, peer, count(m) AS overlap
WHERE overlap >= $minOverlap                                       // weak peers out
ORDER BY overlap DESC
LIMIT $k                                                           // KNN: top-K peers only
MATCH (peer)-[pr:RATED]->(rec:Movie)
WHERE NOT EXISTS { (target)-[:RATED]->(rec) }                      // exclude seen items
WITH rec, sum(pr.rating * overlap) AS score, sum(overlap) AS norm
RETURN rec.movieId AS movieId,
       rec.title   AS title,
       score / norm AS rawScore
ORDER BY rawScore DESC
LIMIT $limit;
```

---

## Item-Based CF

Recommend movies frequently co-rated by the same users as movies the target liked:

```cypher
MATCH (target:User {userId: $userId})-[tr:RATED]->(liked:Movie)
WHERE tr.rating >= $minRating
MATCH (liked)<-[:RATED]-(:User)-[cr:RATED]->(rec:Movie)
WHERE rec <> liked
  AND NOT EXISTS { (target)-[:RATED]->(rec) }
WITH rec, count(*) AS coRated, avg(cr.rating) AS avgPeerRating
RETURN rec.movieId AS movieId,
       coRated * avgPeerRating AS rawScore
ORDER BY rawScore DESC
LIMIT $limit;
```

---

## Scoring Mechanism

The weighted-average score combines peer affinity (similarity proxy) with peer rating value:

```
score(item) = Σ(peerRating × similarity) / Σ(similarity)
```

Here `overlap` (count of co-rated movies) is the similarity proxy for pure Cypher; GDS provides a true cosine similarity (see `neo4j-gds-algorithms`). Dividing by `Σ(similarity)` normalises so prolific peers do not dominate.

---

## Mandatory Filters

| Concern | Filter |
|---|---|
| Discovery (no already-seen) | `NOT EXISTS { (target)-[:RATED]->(rec) }` |
| Noise reduction | `WHERE rating >= $minRating` (e.g. ≥ 3.0) on both legs |
| Performance / KNN | `ORDER BY overlap DESC LIMIT $k` before the second hop |
| Self-match | `WHERE target <> peer` |

---

## Avoiding Join Explosion

The cost driver is the second hop multiplied across all peers. To keep it bounded:

1. **Prune before expanding** — apply rating filters and the top-K peer `LIMIT` *before* matching `(peer)-[:RATED]->(rec)`.
2. **Aggregate early** — collapse to `WITH peer, overlap` before the recommendation match so the expansion runs over K peers, not all co-raters.
3. **Anchor by key** — always start from `(:User {userId:$userId})` so the plan opens with a unique index seek.
4. Never expand both `peer` and `rec` before any aggregation — that is the Cartesian/"join explosion" failure.

---

## Diversity

Apply a light genre boost or small tie-break randomisation in the final ordering to avoid filter bubbles — but only after scoring, never inside the similarity calculation.

---

## Boundaries

- Implement only the traversal/query layer; ranking aggregation and normalisation belong to `recommendation-ranking-optimization`.
- No hardcoded user IDs — `$userId` is always a parameter.
- Seen-item exclusion and self-match filters are mandatory in every CF query.
- Top-K pruning is applied before the second-hop expansion.
