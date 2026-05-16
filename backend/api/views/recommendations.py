"""
Recommendation views (HLD §7.2, §5.4, §4.5).

All routes are PROTECTED (IsAuthenticated — default from REST_FRAMEWORK settings).
userId is always resolved from request.user.pk (validated JWT claim, HLD §5.3).

Endpoints:
  GET /api/v1/recommendations/user-based   — user-based CF (cold-start handled in service)
  GET /api/v1/recommendations/item-based   — item-based CF

Each recommended movie carries the §4.5 XAI explanation object assembled by
RecommendationService.  The view passes it through unchanged (HLD §4.5).
"""

from __future__ import annotations

from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from api.serializers import RecQuerySerializer, RecommendedMovieSerializer
from services.recommendations import RecommendationService


class UserBasedRecommendationsView(APIView):
    """
    GET /api/v1/recommendations/user-based

    Query params: limit (default 20, max 100)

    Success (200):
      { "data": [ <recommended movie with explanation>, … ] }

    Cold-start (< 5 ratings): service transparently returns Global Top Rated
    items with recType=GLOBAL_TOP_RATED in the explanation (HLD §6.5).
    """

    def get(self, request: Request) -> Response:
        query_ser = RecQuerySerializer(data=request.query_params)
        query_ser.is_valid(raise_exception=True)

        user_id: int = request.user.pk
        limit: int = query_ser.validated_data["limit"]

        recommendations = RecommendationService().get_user_based(
            user_id=user_id,
            limit=limit,
        )

        data = RecommendedMovieSerializer(recommendations, many=True).data

        return Response({"data": data}, status=status.HTTP_200_OK)


class ItemBasedRecommendationsView(APIView):
    """
    GET /api/v1/recommendations/item-based

    Query params: limit (default 20, max 100)

    Success (200):
      { "data": [ <recommended movie with explanation>, … ] }
    """

    def get(self, request: Request) -> Response:
        query_ser = RecQuerySerializer(data=request.query_params)
        query_ser.is_valid(raise_exception=True)

        user_id: int = request.user.pk
        limit: int = query_ser.validated_data["limit"]

        recommendations = RecommendationService().get_item_based(
            user_id=user_id,
            limit=limit,
        )

        data = RecommendedMovieSerializer(recommendations, many=True).data

        return Response({"data": data}, status=status.HTTP_200_OK)
