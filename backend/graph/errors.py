"""
Typed error hierarchy for the Graph Service layer.

All neo4j driver exceptions are caught at the repository boundary and
re-raised as subclasses of GraphError.  No raw neo4j text or Cypher
leaks past this module's consumers (HLD §6.3).
"""


class GraphError(Exception):
    """Base error for all graph-backed failures."""


class GraphUnavailableError(GraphError):
    """Neo4j is unreachable or the connection timed out."""


class GraphQueryError(GraphError):
    """A Cypher query failed (constraint violation, bad parameter, etc.)."""


class EntityNotFoundError(GraphError):
    """A requested node (Movie, User, etc.) does not exist in the graph."""


class GraphDuplicateUsernameError(GraphError):
    """
    A User node with the same username already exists.

    Raised by CredentialRepository.create_user_account when Neo4j rejects
    the write due to the C5 UNIQUE constraint on User.username.
    The Service layer maps this to ConflictError → HTTP 409 CONFLICT.
    """
