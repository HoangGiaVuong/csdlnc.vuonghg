"""
Service layer (HLD §6.1, Stage 4).

This package owns all business logic:
  - Typed application error classes (ServiceValidationError, NotFoundError,
    ConflictError, AuthorizationError, AuthenticationError)
  - AuthService         — passwordless login + register alias (Neo4j-only, no
                          password/hash/credential anywhere; HLD §5.1, NFR-6)
  - MovieService        — paginated catalogue browse, genre list, movie detail
  - RatingService       — create/update/delete rating, paginated rating history
  - RecommendationService — user-based CF + cold-start fallback, item-based CF,
                            XAI assembly (HLD §4.5, §6.5)

Layer contract:
  - No Cypher; no neo4j driver/session usage.
  - All public methods accept an authenticated userId (from the token, never
    from request data — HLD §5.3).
  - GraphError subclasses propagate unchanged to the API layer (Stage 5 maps
    them to SERVER_ERROR).
  - Service raises typed application errors for business-rule violations.
"""

from services.auth import AuthService
from services.errors import (
    AuthenticationError,
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ServiceValidationError,
)
from services.movies import MovieService
from services.ratings import RatingService
from services.recommendations import RecommendationService

__all__ = [
    "AuthService",
    "AuthenticationError",
    "AuthorizationError",
    "ConflictError",
    "NotFoundError",
    "ServiceValidationError",
    "MovieService",
    "RatingService",
    "RecommendationService",
]
