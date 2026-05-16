"""
MovieService — catalogue browse, genre list, and single-movie detail.

Business rules owned here (HLD §6.1):
  - Pagination math: skip = (page - 1) * limit; meta = {page, limit, total,
    totalPages} (HLD §4.2).
  - Limit cap: limit must be 1 ≤ limit ≤ 100 (HLD §4.2).
  - Page lower bound: page must be ≥ 1.
  - NotFoundError when get_movie returns None (movie does not exist).

No Cypher, no driver usage.  All data access is delegated to
graph.repositories.MovieRepository.
"""

from __future__ import annotations

import math
from typing import Any

from graph.repositories import MovieRepository
from services.errors import NotFoundError, ServiceValidationError

# Business constants (HLD §4.2)
_LIMIT_MAX = 100
_LIMIT_DEFAULT = 20
_PAGE_DEFAULT = 1


class MovieService:
    """
    Public interface:
      list_movies(user_id, page, limit, title_query, genre) -> dict
      list_genres() -> list[str]
      get_movie(movie_id, user_id) -> dict
    """

    def __init__(self, movie_repo: MovieRepository | None = None) -> None:
        self._movies = movie_repo or MovieRepository()

    # ------------------------------------------------------------------
    # list_movies
    # ------------------------------------------------------------------

    def list_movies(
        self,
        user_id: int,
        page: int = _PAGE_DEFAULT,
        limit: int = _LIMIT_DEFAULT,
        title_query: str | None = None,
        genre: str | None = None,
    ) -> dict[str, Any]:
        """
        Returns paginated movie list with metadata.

        Parameters
        ----------
        user_id : int
            Authenticated user (from JWT — HLD §5.3).  Accepted here for
            future per-user catalogue customisation; not used in the current
            graph query (browse is catalogue-wide).
        page : int
            1-based page number (≥ 1).
        limit : int
            Items per page (1 – 100).
        title_query : str | None
            Optional title substring filter.
        genre : str | None
            Optional genre name filter.

        Returns
        -------
        dict with keys:
          "movies"     : list[dict]   — page of movie rows
          "meta"       : dict         — {page, limit, total, totalPages}

        Raises
        ------
        ServiceValidationError  if page < 1 or limit outside 1–100.
        GraphError subclasses   propagate unchanged.
        """
        self._validate_pagination(page, limit)
        skip = (page - 1) * limit

        rows, total = self._movies.list_movies(
            skip=skip,
            limit=limit,
            title_query=title_query or None,
            genre=genre or None,
        )

        total_pages = math.ceil(total / limit) if total > 0 else 1

        return {
            "movies": rows,
            "meta": {
                "page": page,
                "limit": limit,
                "total": total,
                "totalPages": total_pages,
            },
        }

    # ------------------------------------------------------------------
    # list_genres
    # ------------------------------------------------------------------

    def list_genres(self) -> list[str]:
        """
        Returns all distinct genre names sorted ascending.

        No user_id required — genres are catalogue-wide reference data.

        Returns
        -------
        list[str]

        Raises
        ------
        GraphError subclasses propagate unchanged.
        """
        return self._movies.list_genres()

    # ------------------------------------------------------------------
    # get_movie
    # ------------------------------------------------------------------

    def get_movie(self, movie_id: int, user_id: int) -> dict[str, Any]:
        """
        Returns full movie detail including the requesting user's own rating.

        Parameters
        ----------
        movie_id : int
            Movie to retrieve.
        user_id : int
            Authenticated user (from JWT — HLD §5.3).  Used to include
            userRating in the detail row.

        Returns
        -------
        dict with keys:
          movieId, title, year, genres, avgRating, ratingCount,
          topGenomeTags (list[dict]), userRating (float | None)

        Raises
        ------
        NotFoundError           if the movie does not exist.
        GraphError subclasses   propagate unchanged.
        """
        row = self._movies.get_movie(movie_id=movie_id, user_id=user_id)
        if row is None:
            raise NotFoundError(f"Movie {movie_id} not found")
        return row

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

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
