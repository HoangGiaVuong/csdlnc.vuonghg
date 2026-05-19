"""
Evaluation views — offline accuracy evaluation helpers (HLD NFR-6 / §4.4).

Protected endpoint (IsAuthenticated — default DRF permission).
Callers (e.g. evaluate_accuracy.py) obtain a JWT via the standard passwordless
login endpoint before calling this endpoint, consistent with the rest of the API.

Endpoint:
  POST /api/v1/eval/predict-rating/  — predict a single rating for MAE/RMSE evaluation
"""

from __future__ import annotations

from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from api.serializers import EvalPredictRatingSerializer, EvalPredictRatingResponseSerializer
from services.recommendations import RecommendationService


class EvalPredictRatingView(APIView):
    """
    POST /api/v1/eval/predict-rating/

    Predicts the rating a target user would give a specific movie using the
    same USER_CF (Jaccard) → MOVIE_MEAN → GLOBAL_MEAN three-tier fallback
    that underpins user_based_cf.  Designed for offline hold-out evaluation
    (MAE / RMSE): the caller supplies excludeMovieIds to prevent train/test
    leakage — see predict_rating.cypher for the leak-free guarantee.

    Auth: IsAuthenticated (Bearer JWT).  The evaluator logs in as any valid
    username (e.g. devuser or giavuong1) via POST /api/v1/auth/login/ to
    obtain a token, then includes it on this request.  No special auth scheme.

    Request body (JSON):
      {
        "userId"         : int       — target user (must be positive)
        "movieId"        : int       — movie being predicted (must be positive)
        "excludeMovieIds": [int]     — held-out test set; default [] if omitted
      }

    Success (200):
      {
        "data": {
          "userId"         : int,
          "movieId"        : int,
          "predictedRating": float | null,   — rating scale 0.5–5.0, NOT normalised
          "method"         : string,          — 'USER_CF' | 'MOVIE_MEAN' | 'GLOBAL_MEAN' | 'NO_RESULT'
          "neighboursUsed" : int
        }
      }

    Errors:
      400 VALIDATION_ERROR  — invalid request body
      401                   — missing/expired JWT
      502/503               — graph unavailable
    """

    def post(self, request: Request) -> Response:
        body_ser = EvalPredictRatingSerializer(data=request.data)
        body_ser.is_valid(raise_exception=True)

        user_id: int = body_ser.validated_data["userId"]
        movie_id: int = body_ser.validated_data["movieId"]
        exclude_movie_ids: list[int] = body_ser.validated_data["excludeMovieIds"]

        result = RecommendationService().predict_rating(
            user_id=user_id,
            movie_id=movie_id,
            exclude_movie_ids=exclude_movie_ids,
        )

        out_ser = EvalPredictRatingResponseSerializer(result)
        return Response({"data": out_ser.data}, status=status.HTTP_200_OK)
