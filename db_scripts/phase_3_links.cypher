// ============================================================
// Phase 3 — Apply link.csv properties to Movie nodes
// ============================================================
// Source: link.csv   (columns: movieId, imdbId, tmdbId)
// Produces:
//   - Sets Movie.imdbId and Movie.tmdbId (nullable strings)
//     on already-existing Movie nodes loaded in Phase 1.
//
// Idempotency: MATCH by movieId (C2 index); SET is idempotent.
// Type coercion:
//   - movieId -> toInteger() for the index lookup
//   - imdbId, tmdbId -> stored as strings (may have leading zeros
//     in IMDb IDs; preserving as string is safe per HLD §2.2)
// Rows where the Movie does not yet exist are silently skipped
// (OPTIONAL MATCH + null guard).
// Small file: loaded in a single transaction.
// ============================================================

LOAD CSV WITH HEADERS FROM 'file:///link_clean.csv' AS row
WITH row
WHERE row.movieId IS NOT NULL AND row.movieId <> ''
WITH row,
     toInteger(row.movieId) AS mid
WHERE mid IS NOT NULL
MATCH (m:Movie {movieId: mid})
SET
  m.imdbId = CASE WHEN row.imdbId IS NOT NULL AND row.imdbId <> '' THEN trim(row.imdbId) ELSE null END,
  m.tmdbId = CASE WHEN row.tmdbId IS NOT NULL AND row.tmdbId <> '' THEN trim(row.tmdbId) ELSE null END;
