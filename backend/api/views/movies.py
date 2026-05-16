"""
Movie views (HLD §7.2, §5.4).

All routes are PROTECTED (IsAuthenticated — default from REST_FRAMEWORK settings).
userId is always resolved from request.user.pk (validated JWT claim, HLD §5.3).
No userId is accepted from request body or query params.

Endpoints:
  GET /api/v1/movies              — paginated browse + title search + genre filter
  GET /api/v1/movies/{movieId}    — movie detail incl. caller's own rating
  GET /api/v1/genres              — list all genre names
"""

from __future__ import annotations

from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from api.serializers import (
    MovieDetailSerializer,
    MovieListItemSerializer,
    MovieListQuerySerializer,
)
from services.movies import MovieService


class MovieListView(APIView):
    """
    GET /api/v1/movies

    Query params: page (default 1), limit (default 20, max 100),
                  q (title substring, optional), genre (optional).

    Success (200):
      {
        "data": [ <movie>, … ],
        "meta": { "page", "limit", "total", "totalPages" }
      }
    """

    def get(self, request: Request) -> Response:
        query_ser = MovieListQuerySerializer(data=request.query_params)
        query_ser.is_valid(raise_exception=True)
        params = query_ser.validated_data

        user_id: int = request.user.pk

        result = MovieService().list_movies(
            user_id=user_id,
            page=params["page"],
            limit=params["limit"],
            title_query=params.get("q") or None,
            genre=params.get("genre") or None,
        )

        movies_data = MovieListItemSerializer(result["movies"], many=True).data

        return Response(
            {"data": movies_data, "meta": result["meta"]},
            status=status.HTTP_200_OK,
        )


class MovieDetailView(APIView):
    """
    GET /api/v1/movies/{movieId}

    Path param: movieId (positive integer)

    Success (200):
      { "data": <movie detail with userRating> }
    Errors: 404 NOT_FOUND
    """

    def get(self, request: Request, movie_id: int) -> Response:
        user_id: int = request.user.pk

        movie = MovieService().get_movie(movie_id=movie_id, user_id=user_id)
        movie_data = MovieDetailSerializer(movie).data

        return Response({"data": movie_data}, status=status.HTTP_200_OK)


class GenreListView(APIView):
    """
    GET /api/v1/genres

    Returns all genre names sorted ascending.

    Success (200):
      { "data": [ "Action", "Adventure", … ] }
    """

    def get(self, request: Request) -> Response:
        genres = MovieService().list_genres()
        return Response({"data": genres}, status=status.HTTP_200_OK)
