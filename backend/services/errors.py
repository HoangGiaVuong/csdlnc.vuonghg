"""
Typed application error classes for the Service layer (HLD §6.3, §4.4).

These errors are DISTINCT from graph.GraphError subclasses.  The service
raises these for business-rule violations; the API layer (Stage 5) maps each
to the correct §4.4 HTTP status and error code envelope.

Error taxonomy (§4.4):
  ServiceValidationError  → 400  VALIDATION_ERROR
  NotFoundError           → 404  NOT_FOUND
  ConflictError           → 409  CONFLICT
  AuthorizationError      → 403  AUTHORIZATION_ERROR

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
      - Pagination params outside allowed bounds (page < 1, limit > 100).

    Maps to HTTP 400 / VALIDATION_ERROR (HLD §4.4).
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
      - Duplicate username on registration (Stage 5 auth concern; included
        here so the taxonomy is complete and Stage 5 can re-use the class).
      - Any duplicate-create where update-is-required conflict (HLD §4.4).

    Maps to HTTP 409 / CONFLICT (HLD §4.4).
    """


class AuthorizationError(ServiceError):
    """
    The caller is authenticated but does not own the requested resource.

    Maps to HTTP 403 / AUTHORIZATION_ERROR (HLD §4.4).
    """


class AuthenticationError(ServiceError):
    """
    Credential verification failed during login.

    Raised when the username does not exist OR when the supplied password
    does not match the stored hash.  The two cases are INTENTIONALLY
    indistinguishable to the caller — the client always receives the same
    generic message so that username enumeration is not possible.

    Maps to HTTP 401 / AUTHENTICATION_ERROR (HLD §4.4, §5.1).
    """
