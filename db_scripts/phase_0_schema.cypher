// ============================================================
// Phase 0 — Schema: Unique Constraints + Supporting Indexes
// ============================================================
// Run this BEFORE any data load. All statements are idempotent
// (CREATE CONSTRAINT/INDEX IF NOT EXISTS).
//
// Implements HLD §2.4 constraints C1–C5 and the Movie.title
// supporting index. Backing indexes created automatically by
// the UNIQUE constraint declarations enable O(1) anchor seeks
// (index-free adjacency) required by NFR-2/PRD §1.4.
// ============================================================

// C1 — User.userId UNIQUE (NFR-2: O(1) anchor seek for recommendations)
CREATE CONSTRAINT user_userId_unique IF NOT EXISTS
  FOR (u:User)
  REQUIRE u.userId IS UNIQUE;

// C5 — User.username UNIQUE (HLD §2.4 C5, Feature 1: O(1) login-by-username
//      lookup and duplicate-username detection at registration; constraint
//      applies only to User nodes that carry username — ETL-loaded User nodes
//      set only userId and are unaffected)
CREATE CONSTRAINT user_username_unique IF NOT EXISTS
  FOR (u:User)
  REQUIRE u.username IS UNIQUE;

// C2 — Movie.movieId UNIQUE (NFR-2: O(1) movie detail / item-based anchor)
CREATE CONSTRAINT movie_movieId_unique IF NOT EXISTS
  FOR (m:Movie)
  REQUIRE m.movieId IS UNIQUE;

// C3 — GenomeTag.tagId UNIQUE (deduplicates genome vocabulary; fast genome join)
CREATE CONSTRAINT genomeTag_tagId_unique IF NOT EXISTS
  FOR (g:GenomeTag)
  REQUIRE g.tagId IS UNIQUE;

// C4 — Genre.name UNIQUE (deduplicates genre nodes; fast genre-filter anchor)
CREATE CONSTRAINT genre_name_unique IF NOT EXISTS
  FOR (g:Genre)
  REQUIRE g.name IS UNIQUE;

// Supporting index: Movie.title for title-substring search (Feature 5, NFR-2)
// TEXT index supports CONTAINS / STARTS WITH predicate efficiently.
CREATE TEXT INDEX movie_title_text IF NOT EXISTS
  FOR (m:Movie)
  ON (m.title);

// Supporting range index: Movie.year for year-based filtering
CREATE RANGE INDEX movie_year_range IF NOT EXISTS
  FOR (m:Movie)
  ON (m.year);
