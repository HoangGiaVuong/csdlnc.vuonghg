"""
Rating views (HLD §7.2, §5.4).

All routes are PROTECTED (IsAuthenticated — default from REST_FRAMEWORK settings).
userId is always resolved from request.user.pk (validated JWT claim, HLD §5.3).
No userId is accepted from request body or query params.

Endpoints:
  GET    /api/v1/ratings              — caller's paginated rating history
  POST   /api/v1/ratings              — create rating (201; 409 if exists)
  PUT    /api/v1/ratings/{movieId}    — update rating
  DELETE /api/v1/ratings/{movieId}    — delete rating (204)

CONFLICT enforcement (Stage-4 carry-forward decision):
  POST /api/v1/ratings is strictly create-only.  The view resolves whether a
  rating already exists using MovieService.get_movie() — which already returns
  userRating in the movie detail dict (graph/repositories.py MovieRepository).
  If userRating is not None → the user already has a rating → 409 CONFLICT.

  This approach uses only the existing public service methods and does not
  require any modifications to Stage 3 or Stage 4 (per the layer constraint).
"""

from __future__ import annotations

import logging

from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from api.serializers import (
    PaginationQuerySerializer,
    RatingCreateSerializer,
    RatingHistoryItemSerializer,
    RatingUpdateSerializer,
)
from services.errors import ConflictError
from services.movies import MovieService
from services.ratings import RatingService

logger = logging.getLogger(__name__)


class RatingsView(APIView):
    """
    GET  /api/v1/ratings  — returns the caller's paginated rating history
    POST /api/v1/ratings  — creates a new rating (409 if one already exists)
    """

    def get(self, request: Request) -> Response:
        """
        Returns the authenticated user's paginated rating history.

        Query params: page (default 1), limit (default 20, max 100)
        Success (200):
          {
            "data": [ <rating row>, … ],
            "meta": { "page", "limit", "total", "totalPages" }
          }
        """
        query_ser = PaginationQuerySerializer(data=request.query_params)
        query_ser.is_valid(raise_exception=True)
        params = query_ser.validated_data

        user_id: int = request.user.pk

        result = RatingService().get_rating_history(
            user_id=user_id,
            page=params["page"],
            limit=params["limit"],
        )

        ratings_data = RatingHistoryItemSerializer(result["ratings"], many=True).data

        return Response(
            {"data": ratings_data, "meta": result["meta"]},
            status=status.HTTP_200_OK,
        )

    def post(self, request: Request) -> Response:
        """
        Creates a new rating.  Returns 409 CONFLICT if the user already has a
        rating for the given movie (strict create-only semantic, HLD §4.4).

        The conflict check uses MovieService.get_movie() which returns userRating
        (None if no rating exists) without requiring any new Stage 3/4 methods.

        Request body: { "movie_id": int, "rating": float }
        Success (201): { "data": { "movieId": int, "rating": float } }
        Errors: 400 VALIDATION_ERROR, 404 NOT_FOUND (movie absent), 409 CONFLICT
        """
        serializer = RatingCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user_id: int = request.user.pk
        movie_id: int = serializer.validated_data["movie_id"]
        rating: float = serializer.validated_data["rating"]

        # Strict create-only: check whether user has already rated this movie.
        # MovieService.get_movie returns a dict with "userRating" (None if not rated).
        # This also validates that the movie exists (raises NotFoundError if not).
        movie = MovieService().get_movie(movie_id=movie_id, user_id=user_id)
        if movie.get("userRating") is not None:
            raise ConflictError(
                f"A rating already exists for movie {movie_id}. "
                "Use PUT /api/v1/ratings/{movieId} to update it."
            )

        RatingService().create_rating(
            user_id=user_id,
            movie_id=movie_id,
            rating=rating,
        )

        return Response(
            {"data": {"movieId": movie_id, "rating": rating}},
            status=status.HTTP_201_CREATED,
        )


class RatingDetailView(APIView):
    """
    PUT    /api/v1/ratings/{movieId}  — update an existing rating
    DELETE /api/v1/ratings/{movieId}  — hard-delete the rating

    userId comes from the validated token (HLD §5.3), never from the path/body.
    """

    def put(self, request: Request, movie_id: int) -> Response:
        """
        Update an existing rating.

        Request body: { "rating": float }
        Success (200): { "data": { "movieId": int, "rating": float } }
        Errors: 400 VALIDATION_ERROR
        """
        serializer = RatingUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user_id: int = request.user.pk
        rating: float = serializer.validated_data["rating"]

        RatingService().update_rating(
            user_id=user_id,
            movie_id=movie_id,
            rating=rating,
        )

        return Response(
            {"data": {"movieId": movie_id, "rating": rating}},
            status=status.HTTP_200_OK,
        )

    def delete(self, request: Request, movie_id: int) -> Response:
        """
        Delete the authenticated user's rating for the given movie.

        Success (204): no body
        Errors: 404 NOT_FOUND
        """
        user_id: int = request.user.pk

        RatingService().delete_rating(user_id=user_id, movie_id=movie_id)

        return Response(status=status.HTTP_204_NO_CONTENT)
