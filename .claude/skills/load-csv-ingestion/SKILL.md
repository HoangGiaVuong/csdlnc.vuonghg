---
name: load-csv-ingestion
description: LOAD CSV ingestion reference for the MovieLens dataset. Load before writing idempotent ETL pipelines — load ordering, MERGE idempotency, type coercion, batched transactions, and environment-safe dataset paths.
user-invocable: false
---

## Purpose

This skill specifies the idempotent ETL pipeline for ingesting MovieLens CSVs into Neo4j with `LOAD CSV`. It defines load ordering, the `MERGE` idempotency pattern, type coercion, and batching for large files. It depends on the model in `neo4j-schema-modeling` and the constraints in `graph-performance-optimization`.

---

## Load Order (mandatory)

ETL runs in three strict phases — never load nodes and relationships in one pass:

1. **Constraints first** — create unique constraints (see `graph-performance-optimization`). They double as indexes that make phase 3 lookups fast.
2. **Nodes** — ingest `:User`, `:Movie`, `:Genre`, `:Tag` independently.
3. **Relationships** — `:RATED`, `:IN_GENRE`, `:TAGGED_WITH`, `:HAS_TAG_RELEVANCE`, matching nodes by key.

Loading relationships before the supporting unique constraints exist causes full label scans per row and is the most common ingestion performance failure.

---

## Idempotency — MERGE, never CREATE

Re-running any script must not create duplicates:

```cypher
// Phase 2 — Movie nodes
LOAD CSV WITH HEADERS FROM $moviesCsv AS row
MERGE (m:Movie {movieId: toInteger(row.movieId)})
  ON CREATE SET m.title = row.title,
                m.releaseYear = toInteger(row.year);
```

```cypher
// Phase 3 — RATED relationships
LOAD CSV WITH HEADERS FROM $ratingsCsv AS row
MATCH (u:User  {userId:  toInteger(row.userId)})
MATCH (m:Movie {movieId: toInteger(row.movieId)})
MERGE (u)-[r:RATED]->(m)
  ON CREATE SET r.rating = toFloat(row.rating),
                r.timestamp = toInteger(row.timestamp);
```

- `MERGE` on the **key property only**; set the rest in `ON CREATE SET`.
- In phase 3 use `MATCH` for the endpoints (they already exist) and `MERGE` only the relationship.

---

## Type Coercion

CSV values are always strings — coerce explicitly at the boundary:

| Target type | Function |
|---|---|
| Integer key/count | `toInteger(row.col)` |
| Rating / relevance | `toFloat(row.col)` |
| Epoch timestamp | `toInteger(row.timestamp)` |
| Datetime | `datetime({epochSeconds: toInteger(row.timestamp)})` |

Never store a numeric key or rating as a string — it breaks index seeks and GDS weighting.

---

## Batching Large Files

MovieLens ratings (tens of millions of rows) must not load in a single transaction. Use `CALL { ... } IN TRANSACTIONS`:

```cypher
LOAD CSV WITH HEADERS FROM $ratingsCsv AS row
CALL {
  WITH row
  MATCH (u:User  {userId:  toInteger(row.userId)})
  MATCH (m:Movie {movieId: toInteger(row.movieId)})
  MERGE (u)-[r:RATED]->(m)
    ON CREATE SET r.rating = toFloat(row.rating),
                  r.timestamp = toInteger(row.timestamp)
} IN TRANSACTIONS OF 10000 ROWS;
```

Pick a batch size (5k–50k rows) that fits the container heap. Without batching, large loads exhaust memory ("eager load").

---

## Environment-Safe Paths

Never hardcode an absolute dataset path. Reference files through a parameter resolved from the `/datasets` directory / environment, e.g. `$ratingsCsv = file:///datasets/ratings.csv`. The `.sh` runner injects the dataset root; the `.cypher` files only reference the parameter.

---

## Pipeline Skeleton

```
schema_constraints.cypher   # phase 1
load_nodes.cypher           # phase 2  (User, Movie, Genre, Tag)
load_relationships.cypher   # phase 3  (RATED, IN_GENRE, ...)
import.sh                   # orchestrates order, injects $datasetRoot
```

---

## Boundaries

- Phases run in order: constraints → nodes → relationships. Never merge phases.
- All writes use `MERGE` for idempotency; never `CREATE` for entities that can recur.
- Every CSV value is type-coerced before it is written to the graph.
- Dataset paths come from environment-safe parameters, never literals.
