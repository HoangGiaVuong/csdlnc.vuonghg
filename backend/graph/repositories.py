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

Public API surface (consumed exclusively by the Service layer):
  UserIdentityRepository
    .get_or_create_by_username(username) -> dict  {userId, username, created}
    .ensure_username_unique_constraint() -> None

  MovieRepository
    .list_movies(skip, limit, title_query, genre) -> tuple[list[dict], int]
    .get_movie(movie_id, user_id) -> dict | None
    .list_genres() -> list[str]

  RatingRepository
    .create_or_update_rating(user_id, movie_id, rating, timestamp) -> None
    .delete_rating(user_id, movie_id) -> bool
    .get_rating_history(user_id, skip, limit) -> tuple[list[dict], int]
    .get_rated_count(user_id) -> int

  RecommendationRepository
    .user_based_cf(user_id, min_rating, min_overlap, top_k, limit) -> list[dict]
    .global_top_rated(user_id, min_rating_count, limit) -> list[dict]
    .item_based_cf(user_id, min_rating, top_seeds, top_k, limit) -> list[dict]
    .predict_rating(user_id, movie_id, min_rating, max_seeds, top_k, exclude_movie_ids) -> dict
"""

from __future__ import annotations

import logging
import time
from typing import Any

from neo4j.exceptions import ConstraintError, Neo4jError, ServiceUnavailable

from graph.connection import get_driver
from graph.errors import (
    EntityNotFoundError,
    GraphError,
    GraphQueryError,
    GraphUnavailableError,
)
from graph.queries import (
    QUERY_GLOBAL_TOP_RATED,
    QUERY_ITEM_BASED_CF,
    QUERY_PREDICT_RATING,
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


# ---------------------------------------------------------------------------
# UserIdentityRepository — passwordless username identity (HLD §2.7, §5.1, §6.1)
# ---------------------------------------------------------------------------

class UserIdentityRepository:
    """
    Neo4j username identity repository — the sole owner of User node
    creation and username-based lookup Cypher (HLD §2.7, §6.1).

    This repository is **passwordless**: no credential of any kind is stored,
    hashed, or verified.  A User node carries only userId and username.

    userId allocation scheme (HLD §2.7):
    -------------------------------------
    MovieLens ETL creates User nodes with userId values from the dataset
    (typically 1 – ~6000 for MovieLens-1M).  Login-provisioned users
    MUST NOT collide with those ids.

    An atomic counter node (:Counter {name: 'appUserId'}) is used:
      MERGE (c:Counter {name: 'appUserId'})
      ON CREATE SET c.value = 1000000000
      SET c.value = c.value + 1
      RETURN c.value AS newId

    The counter starts at 1,000,000,000 (one billion) — safely above any
    MovieLens userId.  Counter increment and User node creation occur in the
    SAME write transaction, making userId allocation atomic and race-safe.

    The C5 UNIQUE constraint on User.username (ensured by ensure_username_unique_constraint)
    makes the MERGE (u:User {username:$username}) race-safe at the database level.

    SECURITY CAVEAT (HLD §2.7, NFR-6): no credential is stored or verified.
    Any username is accepted. This is dev/demo ONLY; MUST NOT be deployed publicly.
    """

    # Idempotent get-or-create: MERGE on username (C5 race-safe).
    # On CREATE allocate a fresh userId from the atomic counter (seeded above 1e9).
    # Returns userId, username, and a boolean 'created' flag.
    _GET_OR_CREATE_CYPHER = """
MERGE (u:User {username: $username})
ON CREATE SET u.userId = (
  MERGE (c:Counter {name: 'appUserId'})
  ON CREATE SET c.value = 1000000000
  SET c.value = c.value + 1
  RETURN c.value
)
RETURN u.userId AS userId, u.username AS username,
       (u.userId IS NOT NULL AND u.userId >= 1000000000) AS created
"""

    # Alternative implementation using two-step approach for clarity,
    # since Neo4j MERGE...ON CREATE SET with a subquery is not valid Cypher.
    # The correct approach: allocate counter first inside the same transaction,
    # then MERGE the user using FOREACH or conditional logic.
    _ALLOCATE_COUNTER_CYPHER = """
MERGE (c:Counter {name: 'appUserId'})
ON CREATE SET c.value = 1000000000
SET c.value = c.value + 1
RETURN c.value AS newId
"""

    _MERGE_USER_CYPHER = """
MERGE (u:User {username: $username})
ON CREATE SET u.userId = $userId
RETURN u.userId AS userId, u.username AS username
"""

    _GET_USER_BY_USERNAME_CYPHER = """
MATCH (u:User {username: $username})
RETURN u.userId AS userId, u.username AS username
"""

    # Idempotent constraint ensure (name matches phase_0_schema.cypher C5)
    _ENSURE_USERNAME_CONSTRAINT_CYPHER = (
        "CREATE CONSTRAINT user_username_unique IF NOT EXISTS "
        "FOR (u:User) REQUIRE u.username IS UNIQUE"
    )

    def get_or_create_by_username(self, username: str) -> dict[str, Any]:
        """
        Idempotent get-or-create a User node by username.

        Performs the following atomically in a single write transaction:
          1. Check if a User with the given username already exists.
          2. If not, allocate a fresh userId from the atomic counter
             (MERGE :Counter {name:'appUserId'}, seed=1e9, increment by 1).
          3. MERGE (u:User {username:$username}), ON CREATE SET u.userId = newId.
          4. Return the userId (and username).

        C5 UNIQUE on User.username makes step 3 race-safe — at most one node
        per username even under concurrent login requests.

        Parameters
        ----------
        username : str  — the login handle (already validated by the Service layer)

        Returns
        -------
        dict with keys:
          userId   : int   — stable identity key (>= 1,000,000,001 for new nodes)
          username : str   — the username
          created  : bool  — True if the node was newly provisioned, False if it
                             already existed

        Raises
        ------
        GraphUnavailableError  if Neo4j is unreachable.
        GraphQueryError        for any Cypher failure.
        """
        _allocate_cypher = self._ALLOCATE_COUNTER_CYPHER
        _merge_cypher = self._MERGE_USER_CYPHER
        _get_cypher = self._GET_USER_BY_USERNAME_CYPHER
        _username = username

        def _work(tx) -> dict[str, Any]:
            # Step 1: check for existing user first (avoids wasting a counter value)
            existing = tx.run(_get_cypher, username=_username).single()
            if existing is not None:
                return {
                    "userId": int(existing["userId"]),
                    "username": existing["username"],
                    "created": False,
                }

            # Step 2: allocate a new userId from the atomic counter
            counter_record = tx.run(_allocate_cypher).single()
            if counter_record is None:
                raise GraphQueryError("Counter allocation returned no record")
            new_user_id = int(counter_record["newId"])

            # Step 3: MERGE the user node with the allocated userId
            merge_record = tx.run(_merge_cypher, username=_username, userId=new_user_id).single()
            if merge_record is None:
                raise GraphQueryError("User MERGE returned no record")

            return {
                "userId": int(merge_record["userId"]),
                "username": merge_record["username"],
                "created": True,
            }

        return _safe_write(_work)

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

    def ensure_demo_usernames(self) -> int:
        """
        DEV/DEMO convenience — NFR-6.

        Idempotently assigns username = 'giavuong<i>' to each dataset User node
        with userId i in 1..24, IF AND ONLY IF:
          (a) the node exists (ETL has loaded it), AND
          (b) the node does not already have a username set.

        This guarantees the giavuong1..giavuong24 accounts are loginable after
        every restart for manual verification without interfering with real login
        users or running the full ETL again.

        Safety / idempotency:
          - WHERE u.username IS NULL prevents overwriting any existing username.
          - Nodes absent from the dataset (userId not found) are silently skipped.
          - The C5 UNIQUE constraint on User.username means SET u.username is safe
            as long as the caller only sets usernames not already held by another
            node.  The pattern 'giavuong<i>' is reserved for these nodes; no
            normal login user would occupy them unless they deliberately registered
            with that name (in which case the WHERE guard leaves both untouched).

        Returns the count of nodes that were actually updated (0..24).

        Raises
        ------
        GraphUnavailableError  if Neo4j is unreachable.
        GraphQueryError        for any Cypher failure.
        """
        # Cypher: for each userId 1..24, if the node exists and has no username,
        # set username = 'giavuong' + userId.  Fully idempotent.
        _cypher = (
            "MATCH (u:User {userId: $i}) "
            "WHERE u.username IS NULL "
            "SET u.username = $uname"
        )

        def _work(tx) -> int:
            updated = 0
            for i in range(1, 25):
                uname = f"giavuong{i}"
                result = tx.run(_cypher, i=i, uname=uname)
                summary = result.consume()
                updated += summary.counters.properties_set
            return updated

        return _safe_write(_work)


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
        max_seeds: int = 30,
        per_node_degree_cap: int = 200,
    ) -> list[dict[str, Any]]:
        """
        User-based CF (Jaccard / friend-of-friend).

        Returns list of dicts with keys:
          movieId, title, year, similarityScore, neighbourCount,
          recType, similaritySignal, supportingRatingThreshold, sourceMovie

        Parameters max_seeds and per_node_degree_cap bound the CF fan-out
        to prevent memory blowup on high-degree nodes (diagnostic fix).
        """
        _cypher = QUERY_USER_BASED_CF
        _params = {
            "userId": user_id,
            "minRating": min_rating,
            "minOverlap": min_overlap,
            "topK": top_k,
            "limit": limit,
            "maxSeeds": max_seeds,
            "perNodeDegreeCap": per_node_degree_cap,
        }

        def _work(tx):
            result = tx.run(_cypher, **_params)
            return [record.data() for record in result]

        _t0 = time.perf_counter()
        rows = _safe_read(_work)
        elapsed_ms = (time.perf_counter() - _t0) * 1000
        logger.info(
            "recommendation query timing: type=user_based userId=%s rows=%d elapsed_ms=%.1f",
            user_id,
            len(rows),
            elapsed_ms,
        )
        return rows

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
        per_seed_co_rater_cap: int = 500,
    ) -> list[dict[str, Any]]:
        """
        Item-based CF (shared-rater + tag-genome cosine).

        Returns list of dicts with keys:
          movieId, title, year, similarityScore, recType, similaritySignal,
          sourceMovie (dict {movieId, title}), neighbourCount,
          supportingRatingThreshold

        Parameter per_seed_co_rater_cap bounds the co-rater expansion per seed
        movie to prevent memory blowup on popular titles (diagnostic fix).
        """
        _cypher = QUERY_ITEM_BASED_CF
        _params = {
            "userId": user_id,
            "minRating": min_rating,
            "topSeeds": top_seeds,
            "topK": top_k,
            "limit": limit,
            "perSeedCoRaterCap": per_seed_co_rater_cap,
        }

        def _work(tx):
            result = tx.run(_cypher, **_params)
            return [record.data() for record in result]

        _t0 = time.perf_counter()
        rows = _safe_read(_work)
        elapsed_ms = (time.perf_counter() - _t0) * 1000
        logger.info(
            "recommendation query timing: type=item_based userId=%s rows=%d elapsed_ms=%.1f",
            user_id,
            len(rows),
            elapsed_ms,
        )
        return rows

    def predict_rating(
        self,
        user_id: int,
        movie_id: int,
        min_rating: float,
        max_seeds: int,
        top_k: int,
        exclude_movie_ids: list[int],
    ) -> dict[str, Any]:
        """
        Predict the rating a target user would give a specific movie.

        Executes predict_rating.cypher (USER_CF → MOVIE_MEAN → GLOBAL_MEAN
        three-tier fallback).  Designed for offline hold-out evaluation
        (MAE / RMSE) but callable from the eval HTTP endpoint as well.

        Parameters mirror the Cypher $params:
          user_id          → $userId         int
          movie_id         → $movieId        int
          min_rating       → $minRating      float  (seed qualification threshold)
          max_seeds        → $maxSeeds       int    (seed cap, mirrors user_based_cf)
          top_k            → $topK           int    (neighbour fan-out cap)
          exclude_movie_ids → $excludeMovieIds list[int]  (held-out test set;
                             may be [] for non-held-out runs; leak-free guarantee
                             documented in predict_rating.cypher README section)

        Returns a dict with keys:
          userId          : int
          movieId         : int
          predictedRating : float | None  — rating-scale (0.5–5.0), NOT normalised;
                           None only if the Cypher returns no row (should not
                           occur in practice given three-tier fallback)
          method          : str  — 'USER_CF' | 'MOVIE_MEAN' | 'GLOBAL_MEAN' | 'NO_RESULT'
          neighboursUsed  : int  — neighbours who rated movieId (0 for fallback paths)

        Raises
        ------
        GraphUnavailableError  if Neo4j is unreachable.
        GraphQueryError        for any Cypher failure.
        """
        _cypher = QUERY_PREDICT_RATING
        _params = {
            "userId": user_id,
            "movieId": movie_id,
            "minRating": min_rating,
            "maxSeeds": max_seeds,
            "topK": top_k,
            "excludeMovieIds": exclude_movie_ids,
        }

        def _work(tx) -> dict[str, Any]:
            result = tx.run(_cypher, **_params)
            record = result.single()
            if record is None:
                return {
                    "userId": user_id,
                    "movieId": movie_id,
                    "predictedRating": None,
                    "method": "NO_RESULT",
                    "neighboursUsed": 0,
                }
            return record.data()

        _t0 = time.perf_counter()
        row = _safe_read(_work)
        elapsed_ms = (time.perf_counter() - _t0) * 1000
        logger.info(
            "recommendation query timing: type=predict_rating userId=%s elapsed_ms=%.1f",
            user_id,
            elapsed_ms,
        )
        return row
