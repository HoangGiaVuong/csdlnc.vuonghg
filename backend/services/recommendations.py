"""
RecommendationService — user-based CF, item-based CF, cold-start fallback,
and XAI explanation assembly (HLD §6.1, §6.5, §4.5).

Business rules owned here:
  1. Cold-start decision: probe rating count for the authenticated user;
     if count < COLD_START_THRESHOLD (5), route the USER-BASED request to
     global_top_rated instead of user_based_cf (HLD §6.5, PRD Feature 11).
  2. XAI assembly: build the §4.5 "explanation" object for every recommended
     movie from the graph rows already returned — NO second graph round-trip
     (NFR-1 / PRD §2 NFR-1).
  3. §4.5 similarityScore-null rule: for GLOBAL_TOP_RATED the graph layer
     returns a non-null normScore; this service MUST set it to None per §4.5.
     The graph layer README explicitly documents this as a Stage 4 obligation.
  4. Result limit: honour the caller-supplied limit (≤ LIMIT_MAX=100).

XAI field nulling per §4.5:
  GLOBAL_TOP_RATED : similarityScore=None, neighbourCount=None, sourceMovie=None
  USER_BASED       : sourceMovie=None (neighbourCount and similarityScore kept)
  ITEM_BASED       : neighbourCount=None (sourceMovie and similarityScore kept)

Default algorithm parameters are module-level constants; they SHOULD be
promoted to settings.py if tuning is needed without code changes.
"""

from __future__ import annotations

from typing import Any

from graph.repositories import RatingRepository, RecommendationRepository
from services.errors import ServiceValidationError

# ------------------------------------------------------------------
# Algorithm constants (tuning defaults — HLD §6.5 + cypher/README.md)
# ------------------------------------------------------------------

# Cold-start threshold (HLD §6.5, PRD Feature 11)
COLD_START_THRESHOLD: int = 5

# User-based CF defaults
UB_MIN_RATING: float = 4.0
UB_MIN_OVERLAP: int = 3
UB_TOP_K: int = 50
UB_MAX_SEEDS: int = 30
UB_PER_NODE_DEGREE_CAP: int = 200

# Item-based CF defaults
IB_MIN_RATING: float = 4.0
IB_TOP_SEEDS: int = 20
IB_TOP_K: int = 100
IB_PER_SEED_CO_RATER_CAP: int = 500

# Global top-rated cold-start defaults
GTR_MIN_RATING_COUNT: int = 50

# Pagination cap (HLD §4.2)
LIMIT_MAX: int = 100
LIMIT_DEFAULT: int = 20


class RecommendationService:
    """
    Public interface:
      get_user_based(user_id, limit) -> list[dict]
      get_item_based(user_id, limit) -> list[dict]

    Each returned dict represents one recommended movie and has the shape:
      {
        "movieId"     : int,
        "title"       : str,
        "year"        : int,
        "explanation" : {
          "recType"                  : str,
          "neighbourCount"           : int | None,
          "sourceMovie"              : {"movieId": int, "title": str} | None,
          "similaritySignal"         : str,
          "similarityScore"          : float | None,
          "supportingRatingThreshold": float | None,
        }
      }
    """

    def __init__(
        self,
        rec_repo: RecommendationRepository | None = None,
        rating_repo: RatingRepository | None = None,
    ) -> None:
        self._recs = rec_repo or RecommendationRepository()
        self._ratings = rating_repo or RatingRepository()

    # ------------------------------------------------------------------
    # get_user_based
    # ------------------------------------------------------------------

    def get_user_based(
        self,
        user_id: int,
        limit: int = LIMIT_DEFAULT,
    ) -> list[dict[str, Any]]:
        """
        Return user-based CF recommendations (or cold-start fallback).

        Cold-start decision (HLD §6.5):
          1. Probe rating count for user_id via RatingRepository.get_rated_count.
          2. If count < COLD_START_THRESHOLD → call global_top_rated.
          3. Otherwise → call user_based_cf.

        Parameters
        ----------
        user_id : int — authenticated user (from JWT, HLD §5.3)
        limit   : int — max recommendations (1 – 100)

        Returns
        -------
        list[dict]  — each item: movie fields + "explanation" (§4.5 shape)

        Raises
        ------
        ServiceValidationError  if limit outside 1–LIMIT_MAX.
        GraphError subclasses   propagate unchanged.
        """
        limit = self._validate_limit(limit)

        rated_count = self._ratings.get_rated_count(user_id=user_id)

        if rated_count < COLD_START_THRESHOLD:
            # Cold-start path → Global Top Rated
            rows = self._recs.global_top_rated(
                user_id=user_id,
                min_rating_count=GTR_MIN_RATING_COUNT,
                limit=limit,
            )
            return [self._assemble_global_top_rated(row) for row in rows]
        else:
            # Personalised user-based CF
            rows = self._recs.user_based_cf(
                user_id=user_id,
                min_rating=UB_MIN_RATING,
                min_overlap=UB_MIN_OVERLAP,
                top_k=UB_TOP_K,
                limit=limit,
                max_seeds=UB_MAX_SEEDS,
                per_node_degree_cap=UB_PER_NODE_DEGREE_CAP,
            )
            return [self._assemble_user_based(row) for row in rows]

    # ------------------------------------------------------------------
    # get_item_based
    # ------------------------------------------------------------------

    def get_item_based(
        self,
        user_id: int,
        limit: int = LIMIT_DEFAULT,
    ) -> list[dict[str, Any]]:
        """
        Return item-based CF recommendations.

        Parameters
        ----------
        user_id : int — authenticated user (from JWT, HLD §5.3)
        limit   : int — max recommendations (1 – 100)

        Returns
        -------
        list[dict]  — each item: movie fields + "explanation" (§4.5 shape)

        Raises
        ------
        ServiceValidationError  if limit outside 1–LIMIT_MAX.
        GraphError subclasses   propagate unchanged.
        """
        limit = self._validate_limit(limit)

        rows = self._recs.item_based_cf(
            user_id=user_id,
            min_rating=IB_MIN_RATING,
            top_seeds=IB_TOP_SEEDS,
            top_k=IB_TOP_K,
            limit=limit,
            per_seed_co_rater_cap=IB_PER_SEED_CO_RATER_CAP,
        )
        return [self._assemble_item_based(row) for row in rows]

    # ------------------------------------------------------------------
    # XAI assembly helpers (HLD §4.5)
    # ------------------------------------------------------------------

    @staticmethod
    def _assemble_global_top_rated(row: dict[str, Any]) -> dict[str, Any]:
        """
        Assemble a GLOBAL_TOP_RATED recommendation dict with §4.5 XAI.

        §4.5 rule: similarityScore MUST be null for GLOBAL_TOP_RATED.
        The graph layer (repositories.py, README.md) explicitly documents that
        it returns a non-null normScore here; this method enforces the null.
        neighbourCount and sourceMovie are also null per §4.5.
        """
        return {
            "movieId": row["movieId"],
            "title": row["title"],
            "year": row["year"],
            "explanation": {
                "recType": "GLOBAL_TOP_RATED",
                # §4.5: similarityScore MUST be null for GLOBAL_TOP_RATED
                "similarityScore": None,
                # §4.5: neighbourCount null for GLOBAL_TOP_RATED
                "neighbourCount": None,
                # §4.5: sourceMovie null for GLOBAL_TOP_RATED
                "sourceMovie": None,
                "similaritySignal": row.get("similaritySignal", "AGGREGATE_RATING"),
                "supportingRatingThreshold": row.get("supportingRatingThreshold"),
            },
        }

    @staticmethod
    def _assemble_user_based(row: dict[str, Any]) -> dict[str, Any]:
        """
        Assemble a USER_BASED recommendation dict with §4.5 XAI.

        §4.5 rule: sourceMovie must be null for USER_BASED.
        neighbourCount and similarityScore are populated from the row.
        """
        return {
            "movieId": row["movieId"],
            "title": row["title"],
            "year": row["year"],
            "explanation": {
                "recType": "USER_BASED",
                "similarityScore": row.get("similarityScore"),
                "neighbourCount": row.get("neighbourCount"),
                # §4.5: sourceMovie null for USER_BASED
                "sourceMovie": None,
                "similaritySignal": row.get("similaritySignal", "JACCARD"),
                "supportingRatingThreshold": row.get("supportingRatingThreshold"),
            },
        }

    @staticmethod
    def _assemble_item_based(row: dict[str, Any]) -> dict[str, Any]:
        """
        Assemble an ITEM_BASED recommendation dict with §4.5 XAI.

        §4.5 rule: neighbourCount must be null for ITEM_BASED.
        sourceMovie (dict {movieId, title}) and similarityScore are populated
        from the row.  The graph layer returns sourceMovie as a map; we pass
        it through directly (it already conforms to the §4.5 shape).
        """
        return {
            "movieId": row["movieId"],
            "title": row["title"],
            "year": row["year"],
            "explanation": {
                "recType": "ITEM_BASED",
                "similarityScore": row.get("similarityScore"),
                # §4.5: neighbourCount null for ITEM_BASED
                "neighbourCount": None,
                # sourceMovie: {movieId, title} map from graph row
                "sourceMovie": row.get("sourceMovie"),
                "similaritySignal": row.get("similaritySignal", "TAG_GENOME_OVERLAP"),
                "supportingRatingThreshold": row.get("supportingRatingThreshold"),
            },
        }

    # ------------------------------------------------------------------
    # predict_rating — offline accuracy evaluation (MAE / RMSE)
    # ------------------------------------------------------------------

    def predict_rating(
        self,
        user_id: int,
        movie_id: int,
        exclude_movie_ids: list[int] | None = None,
    ) -> dict:
        """
        Predict the rating user_id would give movie_id.

        Applies the same tuning constants used by get_user_based so that
        offline evaluation is consistent with the live recommendation path
        (UB_MIN_RATING for seed qualification, UB_MAX_SEEDS for seed cap,
        UB_TOP_K for neighbour fan-out).

        Parameters
        ----------
        user_id           : int  — target user
        movie_id          : int  — movie whose rating is predicted
        exclude_movie_ids : list[int] | None
            Held-out test movieIds to exclude from the target user's training
            profile (leak-free evaluation guarantee; see predict_rating.cypher
            README section).  Defaults to [] when None.

        Returns
        -------
        dict with keys:
          userId          : int
          movieId         : int
          predictedRating : float | None  — rating-scale (0.5–5.0), NOT normalised
          method          : str  — 'USER_CF' | 'MOVIE_MEAN' | 'GLOBAL_MEAN' | 'NO_RESULT'
          neighboursUsed  : int

        Raises
        ------
        GraphError subclasses propagate unchanged.
        """
        return self._recs.predict_rating(
            user_id=user_id,
            movie_id=movie_id,
            min_rating=UB_MIN_RATING,
            max_seeds=UB_MAX_SEEDS,
            top_k=UB_TOP_K,
            exclude_movie_ids=exclude_movie_ids if exclude_movie_ids is not None else [],
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _validate_limit(limit: int) -> int:
        """Enforce limit bounds (1 – LIMIT_MAX) as a business safeguard."""
        if limit < 1 or limit > LIMIT_MAX:
            raise ServiceValidationError(
                f"limit must be between 1 and {LIMIT_MAX} (received {limit})"
            )
        return limit
