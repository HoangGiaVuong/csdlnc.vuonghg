// ============================================================
// Phase 4 — Load User nodes + RATED relationships from rating.csv
// ============================================================
// Source: rating.csv   (columns: userId, movieId, rating, timestamp)
// Produces:
//   - (:User {userId})                            [if not present]
//   - (:User)-[:RATED {rating, timestamp}]->(:Movie)
//
// Idempotency:
//   - MERGE User on userId (C1 backing index)
//   - MERGE RATED relationship on (User, Movie) pair; ON CREATE SET
//     properties (ETL data — do not overwrite live user ratings
//     that may have been submitted via the API after initial load)
//
// Type coercion:
//   - userId, movieId -> toInteger()
//   - rating          -> toFloat()
//   - timestamp       -> stored as string (source data is
//     "YYYY-MM-DD HH:MM:SS" datetime format, NOT Unix epoch;
//     see data-mapping ambiguity note in summary)
//
// Batching: CALL { ... } IN TRANSACTIONS OF 10000 ROWS
//   Bounds each transaction to ~10 000 rows so heap stays within
//   the 2G budget (NFR-4) at MovieLens-1M scale (~1M rows, NFR-3).
//   10 000 rows chosen: small enough to keep per-tx memory low,
//   large enough to amortise tx overhead (Neo4j recommends 1k–50k).
//
// Rows failing coercion (null mid/uid/rating) are skipped inside
// the batched call body via WHERE guards.
// ============================================================

LOAD CSV WITH HEADERS FROM 'file:///rating_clean.csv' AS row
CALL {
  WITH row
  WITH row,
       toInteger(row.userId)  AS uid,
       toInteger(row.movieId) AS mid,
       toFloat(row.rating)    AS rtg
  WHERE uid IS NOT NULL AND mid IS NOT NULL AND rtg IS NOT NULL
  MERGE (u:User {userId: uid})
  WITH u, mid, rtg, row
  MATCH (m:Movie {movieId: mid})
  MERGE (u)-[r:RATED]->(m)
    ON CREATE SET
      r.rating    = rtg,
      r.timestamp = row.timestamp
} IN TRANSACTIONS OF 10000 ROWS;
