---
name: graph-performance-optimization
description: Neo4j schema-level performance reference. Load before applying unique constraints, indexes, or relationship-property decisions — constraint syntax, index types, query-plan profiling, and traversal optimisation for recommendation patterns.
user-invocable: false
---

## Purpose

This skill specifies the schema-level performance strategy for the recommendation database: constraints, indexes, relationship-property placement, and query-plan verification. It is applied during phase 1 of ingestion (before any data load) and complements `neo4j-schema-modeling` and `load-csv-ingestion`.

---

## Unique Constraints (primary keys)

A unique constraint enforces integrity **and** creates a backing index used for anchor lookups. Apply one per node key, in the schema-initialisation script that runs before data load:

```cypher
CREATE CONSTRAINT user_id  IF NOT EXISTS FOR (u:User)  REQUIRE u.userId  IS UNIQUE;
CREATE CONSTRAINT movie_id IF NOT EXISTS FOR (m:Movie) REQUIRE m.movieId IS UNIQUE;
CREATE CONSTRAINT genre_nm IF NOT EXISTS FOR (g:Genre) REQUIRE g.name    IS UNIQUE;
CREATE CONSTRAINT tag_id   IF NOT EXISTS FOR (t:Tag)   REQUIRE t.tagId   IS UNIQUE;
```

`IF NOT EXISTS` keeps the script idempotent. These constraints turn the per-row `MATCH (u:User {userId: …})` in phase-3 ingestion from a label scan into an index seek.

---

## Search Indexes (filter properties)

Add range indexes only for properties used in `WHERE`/ordering, not for keys (constraints already index those):

```cypher
CREATE INDEX movie_year IF NOT EXISTS FOR (m:Movie) REQUIRE? ;  // range index
CREATE RANGE INDEX movie_year IF NOT EXISTS FOR (m:Movie) ON (m.releaseYear);
```

| Index type | Use |
|---|---|
| Constraint-backed | Primary keys (`userId`, `movieId`) — automatic |
| `RANGE INDEX` | Numeric/temporal filters (`releaseYear`) |
| `TEXT INDEX` | `CONTAINS`/`STARTS WITH` on `title` |

Do not over-index: each index slows writes during the bulk ratings load.

---

## Relationship Properties

Store interaction metadata on the relationship, not on an intermediate node:

```cypher
(:User)-[:RATED {rating: 4.5, timestamp: 1620000000}]->(:Movie)
```

Reading `r.rating` during a `User`→`Movie`→`User` traversal costs zero extra hops; a separate `Rating` node would double the path length of every collaborative-filtering query.

---

## Query-Plan Verification

Every non-trivial query is checked with `EXPLAIN` (plan only) or `PROFILE` (plan + real db hits):

| Operator in plan | Meaning | Action |
|---|---|---|
| `NodeIndexSeek` / `NodeUniqueIndexSeek` | Good — anchored by index | keep |
| `NodeByLabelScan` | Bad — scanning all nodes of a label | add constraint/index or anchor by key |
| `Eager` | Materialises intermediate rows | restructure query / `LIMIT` early |
| High `DbHits` on a step | Hot path | prune with `WHERE`/degree cap |

A recommendation query that begins with `NodeByLabelScan` instead of `NodeUniqueIndexSeek` is a defect, not a tuning preference.

---

## Pre-computation

When a value is expensive to compute on every deep traversal (e.g. a movie's average rating or rating count), pre-aggregate it onto the `:Movie` node during a maintenance pass and read it as a property. Used by the popularity-penalty logic in `recommendation-ranking-optimization`.

---

## Boundaries

- Constraints and indexes are created **before** data load, in an idempotent schema script.
- Every primary key has a unique constraint; filter properties get range/text indexes only as needed.
- Interaction metadata stays on relationships.
- A query is not "done" until its plan is verified free of label scans on anchored lookups.
