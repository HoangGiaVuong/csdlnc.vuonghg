"""
RatingService — create/update rating, delete rating, paginated rating history.

Business rules owned here (HLD §6.1, §6.2):
  - Rating range: 0.5 ≤ rating ≤ 5.0, half-step increments (e.g. 0.5, 1.0,
    1.5 … 5.0).  Violation → ServiceValidationError.
  - CONFLICT: the graph layer uses MERGE semantics (create-or-update), so
    a bare "create" on an already-rated movie is silently treated as an update
    by the graph.  The service surface exposes both create_rating and
    update_rating as the same underlying call — CONFLICT is raised only when
    the API layer explicitly requires distinguishing the two states (see note
    in create_rating/update_rating docstrings).
  - Delete: if the user has no rating for the given movie the graph layer
    returns False → NotFoundError.
  - All operations are scoped to the authenticated userId (HLD §5.3).

Timestamps: if not supplied by the caller, the current POSIX time is used
(the graph stores timestamp as an int — epoch seconds).
"""

from __future__ import annotations

import math
import time
from typing import Any

from graph.repositories import RatingRepository
from services.errors import NotFoundError, ServiceValidationError

# Business constants
_RATING_MIN = 0.5
_RATING_MAX = 5.0
_LIMIT_MAX = 100
_LIMIT_DEFAULT = 20
_PAGE_DEFAULT = 1


class RatingService:
    """
    Public interface:
      create_rating(user_id, movie_id, rating, timestamp) -> None
      update_rating(user_id, movie_id, rating, timestamp) -> None
      delete_rating(user_id, movie_id) -> None
      get_rating_history(user_id, page, limit) -> dict
    """

    def __init__(self, rating_repo: RatingRepository | None = None) -> None:
        self._ratings = rating_repo or RatingRepository()

    # ------------------------------------------------------------------
    # create_rating
    # ------------------------------------------------------------------

    def create_rating(
        self,
        user_id: int,
        movie_id: int,
        rating: float,
        timestamp: int | None = None,
    ) -> None:
        """
        Create a new rating for the given movie.

        The graph layer uses MERGE semantics, so if a RATED relationship already
        exists it will be updated (overwritten).  Per HLD §4.4 the CONFLICT code
        applies to "duplicate rating create where update is required" — the API
        layer (Stage 5) can check for pre-existence before calling this method
        and raise ConflictError if a strict create-only semantic is needed.
        This service method delegates that distinction to Stage 5 because it
        requires the API contract to decide whether POST should be strict-create
        or upsert.  This method always performs an upsert-safe write.

        Parameters
        ----------
        user_id  : int   — authenticated user (from JWT, HLD §5.3)
        movie_id : int   — target movie
        rating   : float — must satisfy 0.5 ≤ value ≤ 5.0 in 0.5 steps
        timestamp: int | None — epoch seconds; defaults to now()

        Raises
        ------
        ServiceValidationError  on invalid rating value.
        GraphError subclasses   (incl. EntityNotFoundError for absent movie/user)
                                 propagate unchanged.
        """
        self._validate_rating_value(rating)
        ts = timestamp if timestamp is not None else int(time.time())
        self._ratings.create_or_update_rating(
            user_id=user_id,
            movie_id=movie_id,
            rating=rating,
            timestamp=ts,
        )

    # ------------------------------------------------------------------
    # update_rating
    # ------------------------------------------------------------------

    def update_rating(
        self,
        user_id: int,
        movie_id: int,
        rating: float,
        timestamp: int | None = None,
    ) -> None:
        """
        Update an existing rating for the given movie.

        Delegates to the same MERGE-based graph call as create_rating.
        The distinction between create vs update is a concern for the API
        layer (Stage 5) based on the HTTP verb (POST vs PUT).

        Parameters
        ----------
        user_id  : int   — authenticated user (from JWT, HLD §5.3)
        movie_id : int   — target movie
        rating   : float — must satisfy 0.5 ≤ value ≤ 5.0 in 0.5 steps
        timestamp: int | None — epoch seconds; defaults to now()

        Raises
        ------
        ServiceValidationError  on invalid rating value.
        GraphError subclasses   propagate unchanged.
        """
        self._validate_rating_value(rating)
        ts = timestamp if timestamp is not None else int(time.time())
        self._ratings.create_or_update_rating(
            user_id=user_id,
            movie_id=movie_id,
            rating=rating,
            timestamp=ts,
        )

    # ------------------------------------------------------------------
    # delete_rating
    # ------------------------------------------------------------------

    def delete_rating(self, user_id: int, movie_id: int) -> None:
        """
        Hard-delete the authenticated user's rating for the given movie.

        Parameters
        ----------
        user_id  : int — authenticated user (from JWT, HLD §5.3)
        movie_id : int — target movie

        Raises
        ------
        NotFoundError         if the user has no rating for that movie.
        GraphError subclasses propagate unchanged.
        """
        deleted = self._ratings.delete_rating(user_id=user_id, movie_id=movie_id)
        if not deleted:
            raise NotFoundError(
                f"No rating found for user {user_id} on movie {movie_id}"
            )

    # ------------------------------------------------------------------
    # get_rating_history
    # ------------------------------------------------------------------

    def get_rating_history(
        self,
        user_id: int,
        page: int = _PAGE_DEFAULT,
        limit: int = _LIMIT_DEFAULT,
    ) -> dict[str, Any]:
        """
        Returns the authenticated user's paginated rating history.

        Parameters
        ----------
        user_id : int — authenticated user (from JWT, HLD §5.3)
        page    : int — 1-based page number (≥ 1)
        limit   : int — items per page (1 – 100)

        Returns
        -------
        dict with keys:
          "ratings" : list[dict]  — each dict: movieId, title, year, rating,
                                    timestamp
          "meta"    : dict        — {page, limit, total, totalPages}

        Raises
        ------
        ServiceValidationError  if page < 1 or limit outside 1–100.
        GraphError subclasses   propagate unchanged.
        """
        self._validate_pagination(page, limit)
        skip = (page - 1) * limit

        rows, total = self._ratings.get_rating_history(
            user_id=user_id,
            skip=skip,
            limit=limit,
        )

        total_pages = math.ceil(total / limit) if total > 0 else 1

        return {
            "ratings": rows,
            "meta": {
                "page": page,
                "limit": limit,
                "total": total,
                "totalPages": total_pages,
            },
        }

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _validate_rating_value(rating: float) -> None:
        """
        Enforce the 0.5–5.0 half-step business rule (HLD §6.1, PRD Feature 8).

        A valid rating satisfies:
          - 0.5 ≤ rating ≤ 5.0
          - (rating * 2) is an integer  (i.e. half-step aligned)
        """
        if rating < _RATING_MIN or rating > _RATING_MAX:
            raise ServiceValidationError(
                f"Rating must be between {_RATING_MIN} and {_RATING_MAX} "
                f"(received {rating})"
            )
        # Check half-step alignment: multiply by 2, round to nearest integer,
        # then compare back — guards against floating-point imprecision
        # (e.g. 1.5 * 2 = 3.0000000000000004 on some platforms).
        doubled = rating * 2
        if abs(doubled - round(doubled)) > 1e-9:
            raise ServiceValidationError(
                f"Rating must be a multiple of 0.5 (received {rating})"
            )

    @staticmethod
    def _validate_pagination(page: int, limit: int) -> None:
        """Enforce HLD §4.2 pagination bounds as a business safeguard."""
        if page < 1:
            raise ServiceValidationError(
                f"page must be ≥ 1 (received {page})"
            )
        if limit < 1 or limit > _LIMIT_MAX:
            raise ServiceValidationError(
                f"limit must be between 1 and {_LIMIT_MAX} (received {limit})"
            )
