"""
Thin graph helpers used by the API layer.

These helpers exist solely to bridge the gap between Django auth and the
Neo4j graph for operations that Stage 3/4 do not expose as public service
methods.

DESIGN NOTE — Neo4j User node creation on registration (HLD §2.7):
  The HLD states: "On registration the backend allocates a userId, persists
  credentials in Django, and MERGE-s the User node by userId."  However,
  Stage 3 (graph/repositories.py) does not expose a UserRepository or any
  user-node creation method — it was not needed by the recommendation/rating
  queries (which anchor on pre-existing User nodes loaded via ETL).

  Rather than add business logic to the view or modify Stage 3, this helper
  owns a single Cypher MERGE call: MERGE (u:User {userId: $userId}).
  This is intentionally minimal — it creates the User node only; it does not
  add properties beyond userId.  Error handling follows the same pattern as
  the graph layer (wrap driver exceptions as GraphError subclasses).

  This is flagged as an ambiguity in the summary: Stage 3 has no
  UserRepository; this helper fills that gap at the minimum viable level.
"""

from __future__ import annotations

import logging

from neo4j.exceptions import Neo4jError, ServiceUnavailable

from graph.connection import get_driver
from graph.errors import GraphError, GraphQueryError, GraphUnavailableError

logger = logging.getLogger(__name__)

_MERGE_USER_CYPHER = "MERGE (:User {userId: $userId})"


def ensure_neo4j_user_node(user_id: int) -> None:
    """
    MERGE a Neo4j User node for the given userId (HLD §2.7).

    Called on registration after the Django auth user is created.  Idempotent
    — safe to call multiple times (MERGE on the unique constraint C1).

    Parameters
    ----------
    user_id : int
        The Django user PK, used as the Neo4j User.userId.

    Raises
    ------
    GraphUnavailableError   if Neo4j is unreachable.
    GraphQueryError         if the Cypher fails for any other reason.
    """
    _params = {"userId": user_id}

    def _work(tx) -> None:
        tx.run(_MERGE_USER_CYPHER, **_params)

    try:
        with get_driver().session() as session:
            session.execute_write(_work)
        logger.info("Ensured Neo4j User node for userId=%d", user_id)
    except GraphError:
        raise
    except ServiceUnavailable as exc:
        raise GraphUnavailableError(
            "Cannot create Neo4j User node — graph unavailable"
        ) from exc
    except Neo4jError as exc:
        raise GraphQueryError(
            "Failed to create Neo4j User node"
        ) from exc
