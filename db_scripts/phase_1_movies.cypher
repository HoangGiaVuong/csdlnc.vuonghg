// ============================================================
// Phase 1 — Load Movie nodes + Genre nodes + HAS_GENRE edges
// ============================================================
// Source: movie.csv   (columns: movieId, title, genres)
// Produces:
//   - (:Movie {movieId, title, year})
//   - (:Genre {name})
//   - (:Movie)-[:HAS_GENRE]->(:Genre)
//
// Idempotency: MERGE on movieId (C2 backing index) and
//   Genre.name (C4 backing index).
//
// Type coercion:
//   - movieId  -> toInteger()
//   - year     -> parsed from trailing "(YYYY)" in title using
//                 substring extraction; null when no match.
//   - title    -> trimmed string (year suffix retained in title
//                 per HLD §2.2 — stored as-is)
//   - genres   -> split on "|"; "(no genres listed)" rows dropped
//
// Rows where movieId cannot be coerced to integer are skipped
// (toInteger returns null on failure; filtered by WHERE guard).
// ============================================================

LOAD CSV WITH HEADERS FROM 'file:///movie_clean.csv' AS row
WITH row
WHERE row.movieId IS NOT NULL AND row.movieId <> ''
WITH
  toInteger(row.movieId)  AS mid,
  trim(row.title)         AS rawTitle,
  [g IN split(row.genres, '|')
     WHERE trim(g) <> '' AND trim(g) <> '(no genres listed)'
   | trim(g)]             AS genreList
WHERE mid IS NOT NULL

// Parse year from the trailing "(YYYY)" pattern in the title.
// The pattern is: title ends with "(DDDD)" where D is a digit.
// Extract the 4-digit year by slicing: last 5 chars are "(YYYY)",
// so the year occupies positions [size-5 .. size-1) i.e. indices
// size-5 through size-2 inclusive — substring(title, size-5, 4).
WITH mid, rawTitle, genreList,
  CASE
    WHEN size(rawTitle) >= 6
     AND substring(rawTitle, size(rawTitle) - 6, 1) = '('
     AND substring(rawTitle, size(rawTitle) - 1, 1) = ')'
    THEN toInteger(substring(rawTitle, size(rawTitle) - 5, 4))
    ELSE null
  END AS movieYear

MERGE (m:Movie {movieId: mid})
  ON CREATE SET
    m.title = rawTitle,
    m.year  = movieYear
  ON MATCH SET
    m.title = rawTitle,
    m.year  = coalesce(m.year, movieYear)

WITH m, genreList
UNWIND genreList AS genreName
MERGE (g:Genre {name: genreName})
MERGE (m)-[:HAS_GENRE]->(g);
