"""
Single DRF custom exception handler (HLD §6.3, §4.4).

Maps every typed error to the closed error-code taxonomy and §4.1 envelope.
No Cypher text, driver details, or stack traces reach the client.

Mapping table (HLD §4.4):
  DRF ValidationError / ServiceValidationError  → 400  VALIDATION_ERROR
  SimpleJWT / DRF AuthenticationFailed /
    NotAuthenticated                             → 401  AUTHENTICATION_ERROR
  AuthorizationError / DRF PermissionDenied     → 403  AUTHORIZATION_ERROR
  NotFoundError / EntityNotFoundError            → 404  NOT_FOUND
  ConflictError                                  → 409  CONFLICT
  GraphError (any) / unexpected                 → 500  SERVER_ERROR
"""

from __future__ import annotations

import logging

from rest_framework import status
from rest_framework.exceptions import (
    AuthenticationFailed,
    NotAuthenticated,
    PermissionDenied,
    ValidationError as DRFValidationError,
)
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_default_handler

from graph.errors import EntityNotFoundError, GraphError
from services.errors import (
    AuthenticationError,
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ServiceValidationError,
)

logger = logging.getLogger(__name__)


def _error_response(code: str, message: str, details=None, http_status: int = 500) -> Response:
    """Build a §4.1-compliant error envelope."""
    body: dict = {"error": {"code": code, "message": message}}
    if details is not None:
        body["error"]["details"] = details
    return Response(body, status=http_status)


def api_exception_handler(exc: Exception, context: dict) -> Response | None:
    """
    Central exception handler registered via REST_FRAMEWORK["EXCEPTION_HANDLER"].

    Processing order:
      1. Let DRF's default handler run first for auth/permission exceptions it
         natively understands (NotAuthenticated, AuthenticationFailed,
         PermissionDenied) — we re-shape its response into the §4.1 envelope.
      2. Map service-layer typed errors.
      3. Map graph-layer errors → SERVER_ERROR (no driver text exposed).
      4. Catch-all unexpected → SERVER_ERROR (log + sanitised message).
    """
    # -----------------------------------------------------------------------
    # Step 1: let DRF handle its own exceptions first; re-envelope its response
    # -----------------------------------------------------------------------
    drf_response = drf_default_handler(exc, context)

    # -----------------------------------------------------------------------
    # Step 2: DRF auth/permission exceptions → 401/403 envelope
    # -----------------------------------------------------------------------
    if isinstance(exc, (NotAuthenticated, AuthenticationFailed)):
        return _error_response(
            code="AUTHENTICATION_ERROR",
            message=str(exc.detail) if hasattr(exc, "detail") else "Authentication required.",
            http_status=status.HTTP_401_UNAUTHORIZED,
        )

    if isinstance(exc, PermissionDenied):
        return _error_response(
            code="AUTHORIZATION_ERROR",
            message=str(exc.detail) if hasattr(exc, "detail") else "Permission denied.",
            http_status=status.HTTP_403_FORBIDDEN,
        )

    # DRF ValidationError (serializer failures) → 400 VALIDATION_ERROR
    if isinstance(exc, DRFValidationError):
        return _error_response(
            code="VALIDATION_ERROR",
            message="Request validation failed.",
            details=exc.detail,
            http_status=status.HTTP_400_BAD_REQUEST,
        )

    # If DRF handled it but it wasn't one of the above, re-envelope it.
    if drf_response is not None:
        # Generic DRF error — re-shape to §4.1 envelope
        detail = drf_response.data
        if isinstance(detail, dict) and "detail" in detail:
            message = str(detail["detail"])
        elif isinstance(detail, list):
            message = "; ".join(str(d) for d in detail)
        else:
            message = str(detail)
        return _error_response(
            code="SERVER_ERROR",
            message=message,
            http_status=drf_response.status_code,
        )

    # -----------------------------------------------------------------------
    # Step 3: Service-layer typed application errors
    # -----------------------------------------------------------------------
    if isinstance(exc, AuthenticationError):
        return _error_response(
            code="AUTHENTICATION_ERROR",
            message=str(exc),
            http_status=status.HTTP_401_UNAUTHORIZED,
        )

    if isinstance(exc, ServiceValidationError):
        return _error_response(
            code="VALIDATION_ERROR",
            message=str(exc),
            http_status=status.HTTP_400_BAD_REQUEST,
        )

    if isinstance(exc, NotFoundError):
        return _error_response(
            code="NOT_FOUND",
            message=str(exc),
            http_status=status.HTTP_404_NOT_FOUND,
        )

    if isinstance(exc, ConflictError):
        return _error_response(
            code="CONFLICT",
            message=str(exc),
            http_status=status.HTTP_409_CONFLICT,
        )

    if isinstance(exc, AuthorizationError):
        return _error_response(
            code="AUTHORIZATION_ERROR",
            message=str(exc),
            http_status=status.HTTP_403_FORBIDDEN,
        )

    # -----------------------------------------------------------------------
    # Step 4: Graph-layer errors → 500 SERVER_ERROR (no driver text exposed)
    # EntityNotFoundError is a GraphError subclass; map to 404 per HLD §6.3
    # -----------------------------------------------------------------------
    if isinstance(exc, EntityNotFoundError):
        return _error_response(
            code="NOT_FOUND",
            message="The requested resource was not found.",
            http_status=status.HTTP_404_NOT_FOUND,
        )

    if isinstance(exc, GraphError):
        logger.error("GraphError caught by exception handler: %s", exc, exc_info=True)
        return _error_response(
            code="SERVER_ERROR",
            message="An internal server error occurred.",
            http_status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    # -----------------------------------------------------------------------
    # Step 5: Catch-all — unexpected exceptions → 500 SERVER_ERROR
    # -----------------------------------------------------------------------
    logger.exception("Unexpected exception caught by API exception handler: %s", exc)
    return _error_response(
        code="SERVER_ERROR",
        message="An internal server error occurred.",
        http_status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )
