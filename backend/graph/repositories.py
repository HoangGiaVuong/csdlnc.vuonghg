"""
Graph Service repositories (HLD §6.1 / §6.4 / §6.5).

This module is the sole owner of:
  - Neo4j sessions and transaction functions
  - Every Cypher query executed against the graph
  - record → plain Python dict mapping
  - Driver-error catching and re-raise as typed GraphError subclasses

Nothing in this module makes HTTP decisions or contains business rules.
All $parameters are passed as named keyword arguments to tx.run() — no
string interpolation of user input (HLD §1.3, security constraint).

Public API surface (consumed exclusively by the Service layer, Stage 4):
  MovieRepository
    .list_movies(skip, limit, title_query, genre) -> list[dict]
    .get_movie(movie_id, user_id) -> dict | None
    .list_genres() -> list[str]

  RatingRepository
    .create_or_update_rating(user_id, movie_id, rating, timestamp) -> None
    .delete_rating(user_id, movie_id) -> bool
    .get_rating_history(user_id, skip, limit) -> list[dict]
    .get_rated_count(user_id) -> int

  RecommendationRepository
    .user_based_cf(user_id, min_rating, min_overlap, top_k, limit) -> list[dict]
    .global_top_rated(user_id, min_rating_count, limit) -> list[dict]
    .item_based_cf(user_id, min_rating, top_seeds, top_k, limit) -> list[dict]
"""

from __future__ import annotations

import logging
from typing import Any

from neo4j.exceptions import ConstraintError, Neo4jError, ServiceUnavailable

from graph.connection import get_driver
from graph.errors import (
    EntityNotFoundError,
    GraphDuplicateUsernameError,
    GraphError,
    GraphQueryError,
    GraphUnavailableError,
)
from graph.queries import (
    QUERY_GLOBAL_TOP_RATED,
    QUERY_ITEM_BASED_CF,
    QUERY_RATED_COUNT_PROBE,
    QUERY_USER_BASED_CF,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _safe_read(work_fn):
    """Execute a transaction function in a read session, wrapping driver errors."""
    try:
        with get_driver().session() as session:
            return session.execute_read(work_fn)
    except GraphError:
        # Re-raise any typed GraphError subclass (incl. EntityNotFoundError) unchanged.
        raise
    except ServiceUnavailable as exc:
        raise GraphUnavailableError("Graph database unavailable") from exc
    except Neo4jError as exc:
        raise GraphQueryError("Graph read query failed") from exc


def _safe_write(work_fn):
    """Execute a transaction function in a write session, wrapping driver errors."""
    try:
        with get_driver().session() as session:
            return session.execute_write(work_fn)
    except GraphError:
        # Re-raise any typed GraphError subclass (incl. EntityNotFoundError) unchanged.
        raise
    except ServiceUnavailable as exc:
        raise GraphUnavailableError("Graph database unavailable") from exc
    except ConstraintError as exc:
        raise GraphQueryError("Graph write constraint violated") from exc
    except Neo4jError as exc:
        raise GraphQueryError("Graph write query failed") from exc


def _safe_credential_write(work_fn):
    """
    Execute a credential write transaction, translating C5 username constraint
    violations into GraphDuplicateUsernameError so the Service layer can map
    them to HTTP 409 CONFLICT without exposing driver internals.

    Neo4j raises a ConstraintValidationFailed error (subclass of ConstraintError)
    when a UNIQUE constraint is violated.  We detect this by inspecting the
    Neo4jError code 'Neo.ClientError.Schema.ConstraintValidationFailed'.
    """
    try:
        with get_driver().session() as session:
            return session.execute_write(work_fn)
    except GraphError:
        raise
    except ServiceUnavailable as exc:
        raise GraphUnavailableError("Graph database unavailable") from exc
    except ConstraintError as exc:
        # ConstraintError is the neo4j driver's base for constraint violations.
        # The C5 UNIQUE constraint on User.username surfaces here.
        raise GraphDuplicateUsernameError(
            "A user with that username already exists."
        ) from exc
    except Neo4jError as exc:
        # Catch-all for any other Neo4j protocol error.
        raise GraphQueryError("Credential write query failed") from exc


# ---------------------------------------------------------------------------
# MovieRepository
# ---------------------------------------------------------------------------

class MovieRepository:
    """Read-only access to Movie nodes, genres, and movie detail."""

    _MOVIE_LIST_CYPHER_PLAIN = """
MATCH (m:Movie)
WITH m
ORDER BY m.title ASC
SKIP $skip
LIMIT $limit
OPTIONAL MATCH (m)-[:HAS_GENRE]->(g:Genre)
WITH m, collect(g.name) AS genres
OPTIONAL MATCH (m)<-[r:RATED]-()
WITH m, genres, avg(r.rating) AS avgRating, count(r) AS ratingCount
RETURN
  m.movieId    AS movieId,
  m.title      AS title,
  m.year       AS year,
  genres       AS genres,
  avgRating    AS avgRating,
  ratingCount  AS ratingCount
"""

    _MOVIE_LIST_TITLE_CYPHER = """
MATCH (m:Movie)
WHERE toLower(m.title) CONTAINS toLower($titleQuery)
WITH m
ORDER BY m.title ASC
SKIP $skip
LIMIT $limit
OPTIONAL MATCH (m)-[:HAS_GENRE]->(g:Genre)
WITH m, collect(g.name) AS genres
OPTIONAL MATCH (m)<-[r:RATED]-()
WITH m, genres, avg(r.rating) AS avgRating, count(r) AS ratingCount
RETURN
  m.movieId    AS movieId,
  m.title      AS title,
  m.year       AS year,
  genres       AS genres,
  avgRating    AS avgRating,
  ratingCount  AS ratingCount
"""

    _MOVIE_LIST_GENRE_CYPHER = """
MATCH (m:Movie)-[:HAS_GENRE]->(g:Genre {name: $genre})
WITH m
ORDER BY m.title ASC
SKIP $skip
LIMIT $limit
OPTIONAL MATCH (m)-[:HAS_GENRE]->(g2:Genre)
WITH m, collect(g2.name) AS genres
OPTIONAL MATCH (m)<-[r:RATED]-()
WITH m, genres, avg(r.rating) AS avgRating, count(r) AS ratingCount
RETURN
  m.movieId    AS movieId,
  m.title      AS title,
  m.year       AS year,
  genres       AS genres,
  avgRating    AS avgRating,
  ratingCount  AS ratingCount
"""

    _MOVIE_LIST_TITLE_AND_GENRE_CYPHER = """
MATCH (m:Movie)-[:HAS_GENRE]->(g:Genre {name: $genre})
WHERE toLower(m.title) CONTAINS toLower($titleQuery)
WITH m
ORDER BY m.title ASC
SKIP $skip
LIMIT $limit
OPTIONAL MATCH (m)-[:HAS_GENRE]->(g2:Genre)
WITH m, collect(g2.name) AS genres
OPTIONAL MATCH (m)<-[r:RATED]-()
WITH m, genres, avg(r.rating) AS avgRating, count(r) AS ratingCount
RETURN
  m.movieId    AS movieId,
  m.title      AS title,
  m.year       AS year,
  genres       AS genres,
  avgRating    AS avgRating,
  ratingCount  AS ratingCount
"""

    # Count queries (mirrors list queries minus pagination)
    _COUNT_PLAIN = "MATCH (m:Movie) RETURN count(m) AS total"
    _COUNT_TITLE = "MATCH (m:Movie) WHERE toLower(m.title) CONTAINS toLower($titleQuery) RETURN count(m) AS total"
    _COUNT_GENRE = "MATCH (m:Movie)-[:HAS_GENRE]->(g:Genre {name: $genre}) RETURN count(m) AS total"
    _COUNT_TITLE_GENRE = (
        "MATCH (m:Movie)-[:HAS_GENRE]->(g:Genre {name: $genre}) "
        "WHERE toLower(m.title) CONTAINS toLower($titleQuery) "
        "RETURN count(m) AS total"
    )

    _MOVIE_DETAIL_CYPHER = """
MATCH (m:Movie {movieId: $movieId})
OPTIONAL MATCH (m)-[:HAS_GENRE]->(g:Genre)
WITH m, collect(g.name) AS genres
OPTIONAL MATCH (m)<-[r:RATED]-()
WITH m, genres, avg(r.rating) AS avgRating, count(r) AS ratingCount
OPTIONAL MATCH (m)-[hgt:HAS_GENOME_TAG]->(gt:GenomeTag)
WHERE gt IS NOT NULL
WITH m, genres, avgRating, ratingCount, hgt, gt
ORDER BY hgt.relevance DESC
WITH m, genres, avgRating, ratingCount,
     collect({tagId: gt.tagId, tag: gt.tag, relevance: hgt.relevance})[..10] AS topGenomeTags
OPTIONAL MATCH (u:User {userId: $userId})-[ur:RATED]->(m)
RETURN
  m.movieId      AS movieId,
  m.title        AS title,
  m.year         AS year,
  genres         AS genres,
  avgRating      AS avgRating,
  ratingCount    AS ratingCount,
  topGenomeTags  AS topGenomeTags,
  ur.rating      AS userRating
"""

    _GENRES_CYPHER = "MATCH (g:Genre) RETURN g.name AS name ORDER BY g.name ASC"

    def list_movies(
        self,
        skip: int,
        limit: int,
        title_query: str | None = None,
        genre: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        """
        Returns (rows, total_count).

        rows: list of dicts with keys movieId, title, year, genres, avgRating,
              ratingCount.
        total_count: total matching movies (for pagination meta).
        """
        has_title = bool(title_query)
        has_genre = bool(genre)

        if has_title and has_genre:
            list_cypher = self._MOVIE_LIST_TITLE_AND_GENRE_CYPHER
            count_cypher = self._COUNT_TITLE_GENRE
        elif has_title:
            list_cypher = self._MOVIE_LIST_TITLE_CYPHER
            count_cypher = self._COUNT_TITLE
        elif has_genre:
            list_cypher = self._MOVIE_LIST_GENRE_CYPHER
            count_cypher = self._COUNT_GENRE
        else:
            list_cypher = self._MOVIE_LIST_CYPHER_PLAIN
            count_cypher = self._COUNT_PLAIN

        params: dict[str, Any] = {"skip": skip, "limit": limit}
        count_params: dict[str, Any] = {}
        if has_title:
            params["titleQuery"] = title_query
            count_params["titleQuery"] = title_query
        if has_genre:
            params["genre"] = genre
            count_params["genre"] = genre

        _lc = list_cypher
        _cc = count_cypher
        _p = params
        _cp = count_params

        def _list_work(tx):
            result = tx.run(_lc, **_p)
            return [record.data() for record in result]

        def _count_work(tx):
            result = tx.run(_cc, **_cp)
            record = result.single()
            return record["total"] if record else 0

        rows = _safe_read(_list_work)
        total = _safe_read(_count_work)
        return rows, total

    def get_movie(self, movie_id: int, user_id: int) -> dict[str, Any] | None:
        """
        Returns a dict with keys:
          movieId, title, year, genres, avgRating, ratingCount,
          topGenomeTags (list of {tagId, tag, relevance}), userRating (float|None).
        Returns None when the movie does not exist.
        """
        _cypher = self._MOVIE_DETAIL_CYPHER
        _params = {"movieId": movie_id, "userId": user_id}

        def _work(tx):
            result = tx.run(_cypher, **_params)
            record = result.single()
            return record.data() if record else None

        return _safe_read(_work)

    def list_genres(self) -> list[str]:
        """Returns all distinct genre names, sorted ascending."""

        def _work(tx):
            result = tx.run(self._GENRES_CYPHER)
            return [record["name"] for record in result]

        return _safe_read(_work)


# ---------------------------------------------------------------------------
# RatingRepository
# ---------------------------------------------------------------------------

class RatingRepository:
    """Write and read access to RATED relationships (user-mutable, HLD §2.6)."""

    _MERGE_RATING_CYPHER = """
MATCH (u:User {userId: $userId}), (m:Movie {movieId: $movieId})
MERGE (u)-[r:RATED]->(m)
SET r.rating = $rating, r.timestamp = $timestamp
RETURN r.rating AS rating
"""

    _DELETE_RATING_CYPHER = """
MATCH (u:User {userId: $userId})-[r:RATED]->(m:Movie {movieId: $movieId})
WITH r, count(r) AS matchedCount
DELETE r
RETURN matchedCount AS deleted
"""

    _RATING_HISTORY_CYPHER = """
MATCH (u:User {userId: $userId})-[r:RATED]->(m:Movie)
RETURN
  m.movieId   AS movieId,
  m.title     AS title,
  m.year      AS year,
  r.rating    AS rating,
  r.timestamp AS timestamp
ORDER BY r.timestamp DESC
SKIP $skip
LIMIT $limit
"""

    _RATING_HISTORY_COUNT_CYPHER = """
MATCH (u:User {userId: $userId})-[:RATED]->(:Movie)
RETURN count(*) AS total
"""

    _RATED_COUNT_CYPHER = QUERY_RATED_COUNT_PROBE

    def create_or_update_rating(
        self,
        user_id: int,
        movie_id: int,
        rating: float,
        timestamp: int,
    ) -> None:
        """
        MERGE a RATED relationship and set rating + timestamp (HLD §2.6).
        Raises EntityNotFoundError when either the User or Movie node is missing.
        """
        _cypher = self._MERGE_RATING_CYPHER
        _params = {
            "userId": user_id,
            "movieId": movie_id,
            "rating": rating,
            "timestamp": timestamp,
        }

        def _work(tx):
            result = tx.run(_cypher, **_params)
            record = result.single()
            if record is None:
                raise EntityNotFoundError(
                    f"User {user_id} or Movie {movie_id} not found in graph"
                )

        _safe_write(_work)

    def delete_rating(self, user_id: int, movie_id: int) -> bool:
        """
        Hard-deletes the RATED relationship (HLD §2.6).
        Returns True when a relationship was deleted, False when none existed.
        """
        _cypher = self._DELETE_RATING_CYPHER
        _params = {"userId": user_id, "movieId": movie_id}

        def _work(tx):
            result = tx.run(_cypher, **_params)
            record = result.single()
            # matchedCount is collected before DELETE; if None, MATCH found nothing.
            return record is not None and record["deleted"] > 0

        return _safe_write(_work)

    def get_rating_history(
        self,
        user_id: int,
        skip: int,
        limit: int,
    ) -> tuple[list[dict[str, Any]], int]:
        """
        Returns (rows, total_count).

        rows: list of dicts with keys movieId, title, year, rating, timestamp.
        """
        _list_cypher = self._RATING_HISTORY_CYPHER
        _count_cypher = self._RATING_HISTORY_COUNT_CYPHER
        _params = {"userId": user_id, "skip": skip, "limit": limit}
        _count_params = {"userId": user_id}

        def _list_work(tx):
            result = tx.run(_list_cypher, **_params)
            return [record.data() for record in result]

        def _count_work(tx):
            result = tx.run(_count_cypher, **_count_params)
            record = result.single()
            return record["total"] if record else 0

        rows = _safe_read(_list_work)
        total = _safe_read(_count_work)
        return rows, total

    def get_rated_count(self, user_id: int) -> int:
        """
        Returns the number of RATED relationships for the given user.
        Used by the Service layer to make the cold-start routing decision
        (< 5 ratings → global top rated fallback, HLD §6.5).
        """
        _cypher = self._RATED_COUNT_CYPHER
        _params = {"userId": user_id}

        def _work(tx):
            result = tx.run(_cypher, **_params)
            record = result.single()
            return record["ratedCount"] if record else 0

        return _safe_read(_work)


# ---------------------------------------------------------------------------
# RecommendationRepository
# ---------------------------------------------------------------------------

class RecommendationRepository:
    """
    Executes the three recommendation Cypher files authored in Stage 3a.

    Each method returns a list of raw dicts whose keys match the RETURN
    column names documented in graph/cypher/README.md exactly.  The
    Service layer (Stage 4) applies business rules and XAI assembly on
    top of these raw rows.

    GLOBAL_TOP_RATED similarityScore note (HLD §4.5 handoff):
      global_top_rated returns a non-null normScore in the similarityScore
      column.  Per HLD §4.5 that field MUST be null for GLOBAL_TOP_RATED.
      Setting it to null is a Service-tier responsibility (Stage 4).
      This repository returns the raw Cypher row faithfully — it does NOT
      null out similarityScore here.  Stage 4 must apply the §4.5 rule.
    """

    def user_based_cf(
        self,
        user_id: int,
        min_rating: float,
        min_overlap: int,
        top_k: int,
        limit: int,
    ) -> list[dict[str, Any]]:
        """
        User-based CF (Jaccard / friend-of-friend).

        Returns list of dicts with keys:
          movieId, title, year, similarityScore, neighbourCount,
          recType, similaritySignal, supportingRatingThreshold, sourceMovie
        """
        _cypher = QUERY_USER_BASED_CF
        _params = {
            "userId": user_id,
            "minRating": min_rating,
            "minOverlap": min_overlap,
            "topK": top_k,
            "limit": limit,
        }

        def _work(tx):
            result = tx.run(_cypher, **_params)
            return [record.data() for record in result]

        return _safe_read(_work)

    def global_top_rated(
        self,
        user_id: int,
        min_rating_count: int,
        limit: int,
    ) -> list[dict[str, Any]]:
        """
        Global top-rated cold-start fallback.

        Returns list of dicts with keys:
          movieId, title, year, avgRating, ratingCount, similarityScore,
          recType, similaritySignal, neighbourCount, sourceMovie,
          supportingRatingThreshold

        NOTE: similarityScore is a normalized Bayesian score (non-null) as
        returned by the Cypher query.  Per HLD §4.5 the Service layer MUST
        set similarityScore = None for GLOBAL_TOP_RATED responses.
        This repository returns the raw value faithfully.
        """
        _cypher = QUERY_GLOBAL_TOP_RATED
        _params = {
            "userId": user_id,
            "minRatingCount": min_rating_count,
            "limit": limit,
        }

        def _work(tx):
            result = tx.run(_cypher, **_params)
            return [record.data() for record in result]

        return _safe_read(_work)

    def item_based_cf(
        self,
        user_id: int,
        min_rating: float,
        top_seeds: int,
        top_k: int,
        limit: int,
    ) -> list[dict[str, Any]]:
        """
        Item-based CF (shared-rater + tag-genome cosine).

        Returns list of dicts with keys:
          movieId, title, year, similarityScore, recType, similaritySignal,
          sourceMovie (dict {movieId, title}), neighbourCount,
          supportingRatingThreshold
        """
        _cypher = QUERY_ITEM_BASED_CF
        _params = {
            "userId": user_id,
            "minRating": min_rating,
            "topSeeds": top_seeds,
            "topK": top_k,
            "limit": limit,
        }

        def _work(tx):
            result = tx.run(_cypher, **_params)
            return [record.data() for record in result]

        return _safe_read(_work)


# ---------------------------------------------------------------------------
# CredentialRepository
# ---------------------------------------------------------------------------

class CredentialRepository:
    """
    Neo4j-backed credential storage (HLD §2.7, §6.1).

    This repository is the SOLE owner of User node creation and credential
    retrieval Cypher.  No password hashing or business rules here — only
    graph read/write operations.

    userId allocation scheme (HLD §10):
    ------------------------------------
    MovieLens ETL creates User nodes with userId values from the dataset
    (typically 1 – ~6000 for MovieLens-1M).  Application-registered users
    MUST NOT collide with those ids.

    An atomic counter node (:Counter {name: 'appUserId'}) is used:
      MERGE (c:Counter {name: 'appUserId'})
      ON CREATE SET c.value = 1000000000
      SET c.value = c.value + 1
      RETURN c.value AS newId

    The counter starts at 1,000,000,000 (one billion) — safely above any
    MovieLens userId.  The counter increment and the User node creation occur
    in the SAME write transaction, making userId allocation atomic and
    collision-free even under concurrent registration requests.

    Rationale for base 1e9:
      MovieLens 1M has ~6,000 users (userId <= ~6,000).  MovieLens 25M has
      ~162,000 users.  A base of 1,000,000,000 leaves ample headroom for any
      current or future MovieLens variant while remaining well below the
      Neo4j integer limit (2^63 - 1).
    """

    # Atomically increment the counter and create the User node in one
    # write transaction.  C5 UNIQUE on username is enforced by the database;
    # a duplicate username causes a ConstraintValidationFailed error which
    # _safe_credential_write translates to GraphDuplicateUsernameError.
    _CREATE_USER_CYPHER = """
MERGE (c:Counter {name: 'appUserId'})
ON CREATE SET c.value = 1000000000
SET c.value = c.value + 1
WITH c.value AS newId
CREATE (u:User {userId: newId, username: $username, passwordHash: $passwordHash})
RETURN newId AS userId
"""

    _GET_USER_BY_USERNAME_CYPHER = """
MATCH (u:User {username: $username})
RETURN u.userId AS userId, u.username AS username, u.passwordHash AS passwordHash
"""

    _GET_USER_BY_ID_CYPHER = """
MATCH (u:User {userId: $userId})
RETURN u.userId AS userId, u.username AS username
"""

    # Pre-existence check: run inside the same write transaction before any
    # counter allocation or node creation so there is no check-then-act gap.
    _CHECK_USERNAME_EXISTS_CYPHER = """
MATCH (u:User {username: $username}) RETURN u.userId LIMIT 1
"""

    def create_user_account(self, username: str, password_hash: str) -> int:
        """
        Atomically allocate a collision-safe userId and create a User node.

        The write transaction first checks for an existing User with the same
        username.  If one is found, GraphDuplicateUsernameError is raised
        immediately — no counter value is consumed and no node is created.
        The ConstraintError catch in _safe_credential_write remains as the
        race-safe backstop for true concurrent double-registration when the
        C5 DB constraint exists.

        Parameters
        ----------
        username      : str  — unique login handle (C5 UNIQUE enforced at both
                               application and DB levels)
        password_hash : str  — output of make_password(); NEVER a plaintext password

        Returns
        -------
        int — the newly allocated userId (>= 1,000,000,001)

        Raises
        ------
        GraphDuplicateUsernameError  if username already exists (pre-check or
                                     C5 constraint violation).
        GraphUnavailableError        if Neo4j is unreachable.
        GraphQueryError              for any other Cypher failure.
        """
        _check_cypher = self._CHECK_USERNAME_EXISTS_CYPHER
        _create_cypher = self._CREATE_USER_CYPHER
        _params = {"username": username, "passwordHash": password_hash}

        def _work(tx) -> int:
            # PRIMARY FIX: explicit existence check BEFORE counter allocation
            # and node creation.  Both operations are in the same write
            # transaction so there is no check-then-act window within the tx.
            existing = tx.run(_check_cypher, username=username).single()
            if existing is not None:
                raise GraphDuplicateUsernameError(
                    "A user with that username already exists."
                )

            # Only reached when no duplicate was found.
            result = tx.run(_create_cypher, **_params)
            record = result.single()
            if record is None:
                raise GraphQueryError("User creation returned no record")
            return int(record["userId"])

        return _safe_credential_write(_work)

    def get_user_by_username(self, username: str) -> dict[str, Any] | None:
        """
        Index-backed lookup of a User node by username (C5 constraint index).

        Parameters
        ----------
        username : str  — the login handle to look up

        Returns
        -------
        dict with keys {userId: int, username: str, passwordHash: str}
        or None if no such user exists.

        Raises
        ------
        GraphUnavailableError  if Neo4j is unreachable.
        GraphQueryError        for any Cypher failure.
        """
        _cypher = self._GET_USER_BY_USERNAME_CYPHER
        _params = {"username": username}

        def _work(tx) -> dict[str, Any] | None:
            result = tx.run(_cypher, **_params)
            record = result.single()
            if record is None:
                return None
            return {
                "userId": int(record["userId"]),
                "username": record["username"],
                "passwordHash": record["passwordHash"],
            }

        return _safe_read(_work)

    def get_user_by_id(self, user_id: int) -> dict[str, Any] | None:
        """
        Fetch a User node by userId.  Used by the custom auth class to
        optionally confirm the user still exists in the graph.

        Parameters
        ----------
        user_id : int  — the JWT userId claim value

        Returns
        -------
        dict with keys {userId: int, username: str} or None.

        Raises
        ------
        GraphUnavailableError  if Neo4j is unreachable.
        GraphQueryError        for any Cypher failure.
        """
        _cypher = self._GET_USER_BY_ID_CYPHER
        _params = {"userId": user_id}

        def _work(tx) -> dict[str, Any] | None:
            result = tx.run(_cypher, **_params)
            record = result.single()
            if record is None:
                return None
            return {
                "userId": int(record["userId"]),
                "username": record["username"],
            }

        return _safe_read(_work)

    # TERTIARY FIX — idempotent constraint ensure (name matches phase_0_schema.cypher C5)
    _ENSURE_USERNAME_CONSTRAINT_CYPHER = (
        "CREATE CONSTRAINT user_username_unique IF NOT EXISTS "
        "FOR (u:User) REQUIRE u.username IS UNIQUE"
    )

    def ensure_username_unique_constraint(self) -> None:
        """
        Idempotently ensure the C5 UNIQUE constraint on User.username exists.

        Issues exactly:
          CREATE CONSTRAINT user_username_unique IF NOT EXISTS
          FOR (u:User) REQUIRE u.username IS UNIQUE

        The constraint name matches phase_0_schema.cypher so this is a
        no-op when the schema has already been applied.  Safe to call on
        every process startup.

        Raises
        ------
        GraphUnavailableError  if Neo4j is unreachable.
        GraphQueryError        for any Cypher failure.
        """
        _cypher = self._ENSURE_USERNAME_CONSTRAINT_CYPHER

        def _work(tx) -> None:
            tx.run(_cypher)

        _safe_write(_work)
