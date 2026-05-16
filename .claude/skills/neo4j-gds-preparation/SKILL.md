---
name: neo4j-gds-preparation
description: Neo4j Graph Data Science environment-preparation reference. Load before creating in-memory projections for collaborative filtering — plugin validation, gds.graph.project syntax, weight typing, and projection lifecycle/cleanup.
user-invocable: false
---

## Purpose

This skill covers preparing the database environment for the Graph Data Science (GDS) library: validating the plugin, projecting the recommendation subgraph into memory, typing relationship weights, and cleaning projections up. It hands a ready in-memory graph to `neo4j-gds-algorithms`.

---

## Plugin Validation

GDS is a plugin separate from core Neo4j. Verify availability before any projection:

```cypher
RETURN gds.version() AS version;            // fails fast if plugin absent
CALL gds.list() YIELD name RETURN count(*); // procedures authorised?
```

The GDS jar must be in the plugins directory and `dbms.security.procedures.unrestricted=gds.*` set in `neo4j.conf`. Surface a clear error if validation fails — do not proceed to projection.

---

## In-Memory vs On-Disk

GDS algorithms run on an **in-memory graph projection**, a snapshot decoupled from the on-disk store. Mutating the database does not change an existing projection and vice-versa until you write results back. Projections consume heap — they must be explicitly dropped.

---

## Projecting the Recommendation Subgraph

Project only the labels/relationships the algorithms need (`User`, `Movie`, `RATED`), carrying `rating` as a relationship weight:

```cypher
CALL gds.graph.project(
  'recGraph',
  ['User', 'Movie'],
  {
    RATED: {
      type: 'RATED',
      orientation: 'UNDIRECTED',          // similarity needs both directions
      properties: { rating: { property: 'rating', defaultValue: 0.0 } }
    }
  }
) YIELD graphName, nodeCount, relationshipCount;
```

- `rating` must be stored as a **float** on the relationship (guaranteed by `load-csv-ingestion`) to serve as a numeric weight for Cosine/KNN.
- Use `UNDIRECTED` for similarity (user↔user via shared movies); use directed only when the algorithm requires it.
- Project a minimal subgraph — fewer labels/relationships means less RAM and faster runs.

---

## Idempotent Creation

Always check existence before projecting to avoid "graph already exists" errors and stale snapshots:

```cypher
CALL gds.graph.exists('recGraph') YIELD exists
WITH exists WHERE exists
CALL gds.graph.drop('recGraph') YIELD graphName
RETURN graphName;
// then project fresh
```

---

## Memory Estimation

Before projecting/running on large data, estimate to avoid OOM:

```cypher
CALL gds.graph.project.estimate(
  ['User','Movie'], {RATED:{orientation:'UNDIRECTED'}}
) YIELD requiredMemory, bytesMax;
```

Refuse to run if `bytesMax` exceeds available heap; report it rather than crashing the database.

---

## Lifecycle & Cleanup

| Phase | Action |
|---|---|
| Before run | validate plugin → estimate → drop-if-exists → project |
| After run | write/stream results, then `gds.graph.drop('recGraph')` |

Provide a standalone cleanup script that drops the projection so the `collaborative-filtering-writer` can release memory when finished. A leaked projection silently consumes heap until restart.

---

## Boundaries

- Implement only environment preparation and projection lifecycle — not the algorithms themselves.
- Validate the plugin and estimate memory before projecting.
- Projections are created idempotently and always dropped after use.
- Relationship weights (`rating`) must be float-typed before projection.
