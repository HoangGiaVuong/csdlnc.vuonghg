"""
Typed application error classes for the Service layer (HLD §6.3, §4.4).

These errors are DISTINCT from graph.GraphError subclasses.  The service
raises these for business-rule violations; the API layer maps each to the
correct §4.4 HTTP status and error code envelope.

Error taxonomy (§4.4):
  ServiceValidationError  → 400  VALIDATION_ERROR
  AuthenticationError     → 401  AUTHENTICATION_ERROR  (token failures only — see note)
  NotFoundError           → 404  NOT_FOUND
  ConflictError           → 409  CONFLICT
  AuthorizationError      → 403  AUTHORIZATION_ERROR

NOTE on AuthenticationError (HLD §5.1, §6.3):
  Login is passwordless — there is no "wrong credential" case on the login path.
  AuthenticationError is raised ONLY by the custom JWT authentication class
  (api.authentication.Neo4jJWTAuthentication) for missing/invalid/expired tokens
  on protected routes.  The login/register path raises ServiceValidationError
  only (for malformed username → 400).

GraphError subclasses (graph.errors) propagate through the service layer
unchanged and are mapped to 500 SERVER_ERROR by the API exception handler.
The service must NOT catch GraphError and re-raise as a wrong typed error.
"""


class ServiceError(Exception):
    """Base class for all service-layer application errors."""


class ServiceValidationError(ServiceError):
    """
    A business-rule validation failed.

    Raised for:
      - Rating value outside 0.5–5.0 half-step range.
      - Missing, blank, too-long, or invalid-charset username on login (HLD §5.1).
      - Pagination params outside allowed bounds (page < 1, limit > 100).

    Maps to HTTP 400 / VALIDATION_ERROR (HLD §4.4).
    """


class AuthenticationError(ServiceError):
    """
    A token-based authentication failure.

    Raised ONLY by the custom JWT authentication class
    (api.authentication.Neo4jJWTAuthentication) for missing/invalid/expired
    access tokens on protected routes.

    NOT raised on the login path — login is passwordless; any well-formed
    username is accepted (HLD §5.1, NFR-6).

    Maps to HTTP 401 / AUTHENTICATION_ERROR (HLD §4.4).
    """


class NotFoundError(ServiceError):
    """
    A requested resource does not exist.

    Raised for:
      - Movie not found by movieId.
      - Delete rating when the user has no rating for that movie.

    Maps to HTTP 404 / NOT_FOUND (HLD §4.4).
    """


class ConflictError(ServiceError):
    """
    A state conflict prevents the operation.

    Raised for:
      - Duplicate-create where update-is-required conflict (HLD §4.4).

    NOTE: login is idempotent auto-provision — username conflicts never occur
    on the login/register-alias path (HLD §5.1, §6.3).

    Maps to HTTP 409 / CONFLICT (HLD §4.4).
    """


class AuthorizationError(ServiceError):
    """
    The caller is authenticated but does not own the requested resource.

    Maps to HTTP 403 / AUTHORIZATION_ERROR (HLD §4.4).
    """
