---
name: graph-query-performance-tuning
description: Multi-hop Cypher query tuning reference. Load before finalising recommendation traversals — anchor seeks, early LIMIT/aggregation, PROFILE interpretation, super-node degree caps, and Cartesian-product avoidance for sub-second latency.
user-invocable: false
---

## Purpose

This skill specifies the techniques that keep complex multi-hop recommendation queries within sub-second latency as the MovieLens dataset grows. It is applied to every query written under `cypher-collaborative-filtering` and `recommendation-ranking-optimization` before it is considered complete.

---

## Anchor the Search

Every query must begin from a specific node resolved via its unique constraint, never a label scan:

```cypher
MATCH (u:User {userId: $userId})   // NodeUniqueIndexSeek — good
// NOT: MATCH (u:User) WHERE ...   // NodeByLabelScan — rejected
```

The opening operator in `PROFILE` must be `NodeUniqueIndexSeek` / `NodeIndexSeek`. Anything else on an anchored lookup is a defect.

---

## Specify Relationship Direction & Type

Always type and direct relationships to shrink the search space:

```cypher
(u)-[:RATED]->(m)        // typed + directed — narrow
// NOT: (u)--(m)         // untyped, both directions — wide
```

---

## Prune Before Expanding

The cost of multi-hop queries is the fan-out of the second hop. Reduce the working set *before* expanding:

1. Apply `WHERE rating >= $minRating` on the first hop.
2. Aggregate to peers and `ORDER BY overlap DESC LIMIT $k` (top-K) **before** matching `(peer)-[:RATED]->(rec)`.
3. Apply `LIMIT` in sub-queries, not only at the end.

`LIMIT` placed only at the end still forces the engine to expand every path first — push it as early as correctness allows.

---

## PROFILE Interpretation

| Symptom in PROFILE | Cause | Fix |
|---|---|---|
| `NodeByLabelScan` at start | not anchored / missing index | anchor by key; add constraint |
| `Eager` operator | full materialisation mid-query | restructure; avoid aggregation that forces eager |
| Huge `DbHits` on expand | super-node / no pruning | degree cap; prune earlier |
| `CartesianProduct` | independent `MATCH`es with no shared variable | connect patterns or use a sub-query |

Use `EXPLAIN` for the plan shape, `PROFILE` for real db-hits on representative parameters.

---

## Super-Node Degree Caps

Power users with tens of thousands of ratings ("super-nodes") blow up traversal time. Cap processed relationships to keep latency stable:

```cypher
MATCH (u:User {userId: $userId})-[r:RATED]->(m:Movie)
WITH u, m ORDER BY r.timestamp DESC LIMIT 500   // most recent N ratings only
...
```

A bounded, recency-weighted sample of a super-node's ratings gives near-equivalent recommendations at predictable cost.

---

## Aggregation Tuning

- Use `collect()` / `UNWIND` to reshape data, not to build Cartesian products.
- Aggregate (`count`, `sum`) as early as the logic allows to collapse rows before the next expansion.
- Avoid two unconnected `MATCH` clauses before any `WITH` — that produces a Cartesian product.

---

## Acceptance Bar

A recommendation query is done only when, under representative parameters, `PROFILE` shows: an index-seek start, no `Eager`/`CartesianProduct`, early `LIMIT`/aggregation, and bounded db-hits even for super-node inputs.

---

## Boundaries

- Tune the query layer only — scoring/weighting belongs to `recommendation-ranking-optimization`.
- No hardcoded IDs; queries are parameterised and anchored by key.
- Every finalised query is PROFILE-verified against the acceptance bar above.
- Super-node inputs must not degrade API latency — apply degree caps.
