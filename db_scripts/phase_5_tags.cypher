// ============================================================
// Phase 5 — Load User nodes + TAGGED relationships from tag.csv
// ============================================================
// Source: tag.csv   (columns: userId, movieId, tag, timestamp)
// Produces:
//   - (:User {userId})                              [if not present]
//   - (:User)-[:TAGGED {tag, timestamp}]->(:Movie)
//
// HLD §2.3: free-text tags are stored as a property on the TAGGED
// relationship (not promoted to nodes — sparse, unconstrained text
// with super-node risk; no feature benefit as nodes per HLD §2.2).
//
// Idempotency:
//   - MERGE User on userId (C1 backing index)
//   - MERGE TAGGED on (User, Movie) pair; ON CREATE SET properties.
//     NOTE: a single (User, Movie) pair may appear multiple times
//     in tag.csv with different tag strings. MERGE collapses these
//     to one relationship; the last tag written wins on ON CREATE.
//     This is acceptable per HLD §2.3 (the relationship is used
//     as a weak signal, not for per-tag enumeration).
//
// Type coercion:
//   - userId, movieId -> toInteger()
//   - tag             -> trimmed string (free text, no numeric coercion)
//   - timestamp       -> stored as string (source data is
//     "YYYY-MM-DD HH:MM:SS" datetime format, NOT Unix epoch)
//
// Batching: CALL { ... } IN TRANSACTIONS OF 10000 ROWS
//   tag.csv is smaller than rating.csv but still benefits from
//   batching to avoid heap exhaustion on large deployments.
//
// Rows failing coercion (null uid/mid) are skipped via WHERE guards.
// ============================================================

LOAD CSV WITH HEADERS FROM 'file:///tag_clean.csv' AS row
CALL {
  WITH row
  WITH row,
       toInteger(row.userId)  AS uid,
       toInteger(row.movieId) AS mid
  WHERE uid IS NOT NULL AND mid IS NOT NULL
    AND row.tag IS NOT NULL AND row.tag <> ''
  MERGE (u:User {userId: uid})
  WITH u, mid, row
  MATCH (m:Movie {movieId: mid})
  MERGE (u)-[t:TAGGED]->(m)
    ON CREATE SET
      t.tag       = trim(row.tag),
      t.timestamp = row.timestamp
} IN TRANSACTIONS OF 10000 ROWS;
