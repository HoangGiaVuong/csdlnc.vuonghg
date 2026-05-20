"""
Recommendation views (HLD §7.2, §5.4, §4.5, §6.5.5).

All routes are PROTECTED (IsAuthenticated — default from REST_FRAMEWORK settings).
userId is always resolved from request.user.pk (validated JWT claim, HLD §5.3).

Endpoints:
  GET /api/v1/recommendations/user-based   — user-based CF (cold-start handled in service)
  GET /api/v1/recommendations/item-based   — item-based CF

Optional query param: engine='baseline'|'optimized' (default from
settings.DEFAULT_RECOMMENDATION_ENGINE, env-overridable per HLD §10.9).

Each recommended movie carries the §4.5 XAI explanation object assembled by
RecommendationService.  The view passes it through unchanged (HLD §4.5).

The response envelope is contract-preserving between engine variants — only
the explanation.similaritySignal value differs in the payload.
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

    Query params:
      limit  (int, default 20, max 100)
      engine (str, optional) — 'baseline' | 'optimized'
                               Default: settings.DEFAULT_RECOMMENDATION_ENGINE

    Success (200):
      { "data": [ <recommended movie with explanation>, … ] }

    Cold-start (< 5 ratings): service transparently returns Global Top Rated
    items with recType=GLOBAL_TOP_RATED in the explanation (HLD §6.5).
    Cold-start gate is applied FIRST regardless of the engine parameter.

    Engine routing (HLD §6.5.5):
      'optimized' — GDS precomputed SIMILAR_TO edges (NFR-1 ≤500ms p95 path)
      'baseline'  — on-demand Jaccard multi-hop CF
    Response envelope is identical for both engines (contract-preserving).

    Errors:
      400 VALIDATION_ERROR  — invalid limit or engine value
      401                   — missing/expired JWT
      502/503               — graph unavailable
    """

    def get(self, request: Request) -> Response:
        query_ser = RecQuerySerializer(data=request.query_params)
        query_ser.is_valid(raise_exception=True)

        user_id: int = request.user.pk
        limit: int = query_ser.validated_data["limit"]
        engine: str = query_ser.get_engine()

        recommendations = RecommendationService().get_user_based(
            user_id=user_id,
            limit=limit,
            engine=engine,
        )

        data = RecommendedMovieSerializer(recommendations, many=True).data

        return Response({"data": data}, status=status.HTTP_200_OK)


class ItemBasedRecommendationsView(APIView):
    """
    GET /api/v1/recommendations/item-based

    Query params:
      limit  (int, default 20, max 100)
      engine (str, optional) — 'baseline' | 'optimized'
                               Default: settings.DEFAULT_RECOMMENDATION_ENGINE

    Success (200):
      { "data": [ <recommended movie with explanation>, … ] }

    Engine routing (HLD §6.5.5):
      'optimized' — GDS precomputed SIMILAR_TO_ITEM edges (NFR-1 ≤500ms p95 path)
      'baseline'  — on-demand shared-rater + tag-genome CF
    Response envelope is identical for both engines (contract-preserving).

    Errors:
      400 VALIDATION_ERROR  — invalid limit or engine value
      401                   — missing/expired JWT
      502/503               — graph unavailable
    """

    def get(self, request: Request) -> Response:
        query_ser = RecQuerySerializer(data=request.query_params)
        query_ser.is_valid(raise_exception=True)

        user_id: int = request.user.pk
        limit: int = query_ser.validated_data["limit"]
        engine: str = query_ser.get_engine()

        recommendations = RecommendationService().get_item_based(
            user_id=user_id,
            limit=limit,
            engine=engine,
        )

        data = RecommendedMovieSerializer(recommendations, many=True).data

        return Response({"data": data}, status=status.HTTP_200_OK)
