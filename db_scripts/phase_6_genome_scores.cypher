// ============================================================
// Phase 6 — Load HAS_GENOME_TAG relationships from genome_scores.csv
// ============================================================
// Source: genome_scores.csv   (columns: movieId, tagId, relevance)
// Produces:
//   - (:Movie)-[:HAS_GENOME_TAG {relevance}]->(:GenomeTag)
//
// Prerequisites: Movie nodes (Phase 1) and GenomeTag nodes (Phase 2)
//   must exist before this phase runs.
//
// Idempotency:
//   - MATCH both endpoints (Movie via C2, GenomeTag via C3 — both
//     have unique constraint backing indexes for O(1) seeks)
//   - MERGE HAS_GENOME_TAG on (Movie, GenomeTag) pair
//   - ON CREATE SET / ON MATCH SET relevance (genome relevance is
//     static from the dataset; setting on both create and match
//     keeps it current on re-runs)
//
// Type coercion:
//   - movieId  -> toInteger()
//   - tagId    -> toInteger()
//   - relevance -> toFloat()  (0.0–1.0 per HLD §2.3)
//
// Batching: CALL { ... } IN TRANSACTIONS OF 10000 ROWS
//   genome_scores.csv is the largest file (movieCount × tagCount
//   combinations, potentially millions of rows). Batch size 10 000
//   keeps transactions within the 2G heap budget (NFR-4).
//
// Rows failing coercion or where either endpoint is missing are
// skipped silently (WHERE + MATCH guards).
// ============================================================

LOAD CSV WITH HEADERS FROM 'file:///genome_scores_clean.csv' AS row
CALL {
  WITH row
  WITH row,
       toInteger(row.movieId)  AS mid,
       toInteger(row.tagId)    AS tid,
       toFloat(row.relevance)  AS rel
  WHERE mid IS NOT NULL AND tid IS NOT NULL AND rel IS NOT NULL
  MATCH (m:Movie    {movieId: mid})
  MATCH (g:GenomeTag {tagId:  tid})
  MERGE (m)-[h:HAS_GENOME_TAG]->(g)
    ON CREATE SET h.relevance = rel
    ON MATCH  SET h.relevance = rel
} IN TRANSACTIONS OF 10000 ROWS;
