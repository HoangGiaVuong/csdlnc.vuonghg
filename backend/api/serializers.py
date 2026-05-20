"""
DRF Serializers for request validation (HLD §6.2).

All external inputs (body, query params, path-derived values) are validated
at the API boundary via these serializers before any service method is called.
Invalid inputs raise DRF ValidationError → 400 VALIDATION_ERROR via the
exception handler.

Serializers are plain serializers.Serializer (not ModelSerializer) because
application data lives in Neo4j, not the ORM.  They validate and shape only —
no database access, no business logic.

Constraints enforced here (HLD §6.2, §5.1):
  - username: trimmed, non-empty, 1–64 chars, charset ^[A-Za-z0-9._-]+$
    (mirrors the §5.1 rule enforced at the service layer for defense-in-depth)
  - NO password field anywhere — login is passwordless username-only (NFR-6)
  - rating ∈ {0.5, 1.0, 1.5, … 5.0}  (half-step, 0.5 ≤ x ≤ 5.0)
  - pagination: page ≥ 1, 1 ≤ limit ≤ 100 (HLD §4.2)
  - search/genre: optional strings, stripped of whitespace
  - rec limit: 1 ≤ limit ≤ 100
"""

from __future__ import annotations

import re

from django.conf import settings
from rest_framework import serializers

# HLD §5.1 username charset pattern — mirrors service-layer rule
_USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")


# ---------------------------------------------------------------------------
# Auth serializers — passwordless username-only (HLD §5.1, NFR-6)
# ---------------------------------------------------------------------------

class UsernameOnlySerializer(serializers.Serializer):
    """
    Validates the username for POST /api/v1/auth/login/ and
    POST /api/v1/auth/register/ (register is a login alias).

    HLD §5.1 rule:
      - trim surrounding whitespace
      - after trim: non-empty
      - length 1–64 characters
      - charset ^[A-Za-z0-9._-]+$

    NO password field.  This serializer is intentionally credential-free.
    """

    username = serializers.CharField(
        min_length=1,
        max_length=64,
        trim_whitespace=True,
    )

    def validate_username(self, value: str) -> str:
        """Enforce charset ^[A-Za-z0-9._-]+$ per HLD §5.1."""
        if not _USERNAME_PATTERN.match(value):
            raise serializers.ValidationError(
                "Only alphanumerics, dots, underscores, and hyphens are allowed "
                "([A-Za-z0-9._-])."
            )
        return value


# Aliases kept so imports in views remain clear
LoginSerializer = UsernameOnlySerializer
RegisterSerializer = UsernameOnlySerializer


class RefreshTokenSerializer(serializers.Serializer):
    """Validates the request body for POST /api/v1/auth/refresh/."""

    refresh = serializers.CharField(min_length=1)


# ---------------------------------------------------------------------------
# Movie / catalogue serializers
# ---------------------------------------------------------------------------

class MovieListQuerySerializer(serializers.Serializer):
    """
    Validates query params for GET /api/v1/movies.

    All params are optional; defaults mirror HLD §4.2.
    """

    page = serializers.IntegerField(min_value=1, default=1)
    limit = serializers.IntegerField(min_value=1, max_value=100, default=20)
    q = serializers.CharField(
        max_length=255,
        required=False,
        allow_blank=True,
        trim_whitespace=True,
    )
    genre = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=True,
        trim_whitespace=True,
    )


class PaginationQuerySerializer(serializers.Serializer):
    """
    Validates pagination query params for list endpoints.
    Reused for GET /api/v1/ratings.
    """

    page = serializers.IntegerField(min_value=1, default=1)
    limit = serializers.IntegerField(min_value=1, max_value=100, default=20)


# ---------------------------------------------------------------------------
# Rating serializers
# ---------------------------------------------------------------------------

class RatingCreateSerializer(serializers.Serializer):
    """
    Validates body for POST /api/v1/ratings.

    rating must be a half-step value in [0.5, 5.0] (HLD §6.2, §4.4).
    movie_id must be a positive integer.
    """

    movie_id = serializers.IntegerField(min_value=1)
    rating = serializers.FloatField(min_value=0.5, max_value=5.0)

    def validate_rating(self, value: float) -> float:
        """Enforce half-step alignment: rating * 2 must be a whole integer."""
        doubled = value * 2
        if abs(doubled - round(doubled)) > 1e-9:
            raise serializers.ValidationError(
                "Rating must be a multiple of 0.5 (e.g. 0.5, 1.0, 1.5, … 5.0)."
            )
        return value


class RatingUpdateSerializer(serializers.Serializer):
    """
    Validates body for PUT /api/v1/ratings/{movieId}.

    Only the rating value is updated; movie_id comes from the URL path.
    """

    rating = serializers.FloatField(min_value=0.5, max_value=5.0)

    def validate_rating(self, value: float) -> float:
        """Enforce half-step alignment."""
        doubled = value * 2
        if abs(doubled - round(doubled)) > 1e-9:
            raise serializers.ValidationError(
                "Rating must be a multiple of 0.5 (e.g. 0.5, 1.0, 1.5, … 5.0)."
            )
        return value


# ---------------------------------------------------------------------------
# Recommendation serializers
# ---------------------------------------------------------------------------

_VALID_ENGINES = ("baseline", "optimized")
_VALID_METHODS = ("USER_CF", "ITEM_CF")


class RecQuerySerializer(serializers.Serializer):
    """
    Validates query params for GET /api/v1/recommendations/user-based
    and GET /api/v1/recommendations/item-based.

    Optional engine param (HLD §6.5.5):
      'baseline'  — on-demand Jaccard / shared-rater CF (original queries)
      'optimized' — GDS precomputed SIMILAR_TO / SIMILAR_TO_ITEM edges
      default     — settings.DEFAULT_RECOMMENDATION_ENGINE (env-overridable per §10.9)

    Invalid engine value → 400 VALIDATION_ERROR (field 'engine').
    """

    limit = serializers.IntegerField(min_value=1, max_value=100, default=20)
    engine = serializers.CharField(required=False, allow_blank=False)

    def validate_engine(self, value: str) -> str:
        if value not in _VALID_ENGINES:
            raise serializers.ValidationError(
                f"engine must be one of {_VALID_ENGINES}. Received: '{value}'."
            )
        return value

    def get_engine(self) -> str:
        """
        Return the validated engine value, falling back to settings default.
        Must be called after is_valid().
        """
        return self.validated_data.get(
            "engine",
            getattr(settings, "DEFAULT_RECOMMENDATION_ENGINE", "optimized"),
        )


# ---------------------------------------------------------------------------
# Response output serializers (shaping service output for the envelope)
# ---------------------------------------------------------------------------

class GenomeTagSerializer(serializers.Serializer):
    """Shapes a single genome tag dict from the service layer."""

    tagId = serializers.IntegerField()
    tag = serializers.CharField()
    relevance = serializers.FloatField()


class MovieListItemSerializer(serializers.Serializer):
    """Shapes a single movie row from MovieService.list_movies."""

    movieId = serializers.IntegerField()
    title = serializers.CharField()
    year = serializers.IntegerField(allow_null=True)
    genres = serializers.ListField(child=serializers.CharField())
    avgRating = serializers.FloatField(allow_null=True)
    ratingCount = serializers.IntegerField()


class MovieDetailSerializer(serializers.Serializer):
    """Shapes the full movie detail dict from MovieService.get_movie."""

    movieId = serializers.IntegerField()
    title = serializers.CharField()
    year = serializers.IntegerField(allow_null=True)
    genres = serializers.ListField(child=serializers.CharField())
    avgRating = serializers.FloatField(allow_null=True)
    ratingCount = serializers.IntegerField()
    topGenomeTags = GenomeTagSerializer(many=True)
    userRating = serializers.FloatField(allow_null=True)


class RatingHistoryItemSerializer(serializers.Serializer):
    """Shapes a single rating history row from RatingService.get_rating_history."""

    movieId = serializers.IntegerField()
    title = serializers.CharField()
    year = serializers.IntegerField(allow_null=True)
    rating = serializers.FloatField()
    timestamp = serializers.IntegerField()


class ExplanationSerializer(serializers.Serializer):
    """Shapes the §4.5 XAI explanation object."""

    recType = serializers.CharField()
    neighbourCount = serializers.IntegerField(allow_null=True)
    sourceMovie = serializers.DictField(allow_null=True)
    similaritySignal = serializers.CharField()
    similarityScore = serializers.FloatField(allow_null=True)
    supportingRatingThreshold = serializers.FloatField(allow_null=True)


class RecommendedMovieSerializer(serializers.Serializer):
    """Shapes a single recommended movie including the §4.5 XAI explanation."""

    movieId = serializers.IntegerField()
    title = serializers.CharField()
    year = serializers.IntegerField(allow_null=True)
    explanation = ExplanationSerializer()


class MetaSerializer(serializers.Serializer):
    """Shapes the §4.2 pagination meta object."""

    page = serializers.IntegerField()
    limit = serializers.IntegerField()
    total = serializers.IntegerField()
    totalPages = serializers.IntegerField()


# ---------------------------------------------------------------------------
# Eval serializers — offline accuracy evaluation (POST /api/v1/eval/predict-rating/)
# ---------------------------------------------------------------------------

class EvalPredictRatingSerializer(serializers.Serializer):
    """
    Validates the request body for POST /api/v1/eval/predict-rating/.

    userId and movieId must be positive integers.
    excludeMovieIds is a list of positive integers representing the held-out
    test set for leak-free evaluation; defaults to [] when omitted.
    method selects the prediction algorithm (HLD §6.5.6):
      'USER_CF'  — user-based Jaccard CF → MOVIE_MEAN → GLOBAL_MEAN (default)
      'ITEM_CF'  — item-based combined similarity CF → MOVIE_MEAN → GLOBAL_MEAN
    Invalid method value → 400 VALIDATION_ERROR (field 'method').
    """

    userId = serializers.IntegerField(min_value=1)
    movieId = serializers.IntegerField(min_value=1)
    excludeMovieIds = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
        default=list,
    )
    method = serializers.CharField(required=False, default="USER_CF")

    def validate_method(self, value: str) -> str:
        if value not in _VALID_METHODS:
            raise serializers.ValidationError(
                f"method must be one of {_VALID_METHODS}. Received: '{value}'."
            )
        return value


class EvalPredictRatingResponseSerializer(serializers.Serializer):
    """Shapes the predict_rating result dict from RecommendationService."""

    userId = serializers.IntegerField()
    movieId = serializers.IntegerField()
    predictedRating = serializers.FloatField(allow_null=True)
    method = serializers.CharField()
    neighboursUsed = serializers.IntegerField()
