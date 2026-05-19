"""
API URL routing (HLD §5.4, §7.2).

All routes are mounted under /api/v1/ (set in config/urls.py).

Route classification (HLD §5.4):
  PUBLIC  (AllowAny):
    POST  auth/register/
    POST  auth/login/
    POST  auth/refresh/

  PROTECTED (IsAuthenticated — default DRF permission):
    GET   movies/
    GET   movies/<int:movie_id>/
    GET   genres/
    GET   ratings/          — history (paginated)
    POST  ratings/          — create
    PUT   ratings/<int:movie_id>/
    DELETE ratings/<int:movie_id>/
    GET   recommendations/user-based/
    GET   recommendations/item-based/

Token refresh is handled by a custom TokenRefreshView (no ORM).
Errors from that view are enveloped by the custom exception handler.
"""

from django.urls import path

from api.views.auth import LoginView, RegisterView, TokenRefreshView
from api.views.eval import EvalPredictRatingView
from api.views.movies import GenreListView, MovieDetailView, MovieListView
from api.views.ratings import RatingDetailView, RatingsView
from api.views.recommendations import ItemBasedRecommendationsView, UserBasedRecommendationsView

urlpatterns = [
    # -----------------------------------------------------------------------
    # Auth — public
    # -----------------------------------------------------------------------
    path("auth/register/", RegisterView.as_view(), name="auth-register"),
    path("auth/login/", LoginView.as_view(), name="auth-login"),
    path("auth/refresh/", TokenRefreshView.as_view(), name="auth-refresh"),

    # -----------------------------------------------------------------------
    # Movies — protected
    # -----------------------------------------------------------------------
    path("movies/", MovieListView.as_view(), name="movie-list"),
    path("movies/<int:movie_id>/", MovieDetailView.as_view(), name="movie-detail"),
    path("genres/", GenreListView.as_view(), name="genre-list"),

    # -----------------------------------------------------------------------
    # Ratings — protected
    # GET  /ratings/             → rating history (paginated)
    # POST /ratings/             → create a new rating
    # PUT  /ratings/<movie_id>/  → update an existing rating
    # DELETE /ratings/<movie_id>/ → delete a rating
    # -----------------------------------------------------------------------
    path("ratings/", RatingsView.as_view(), name="ratings"),
    path("ratings/<int:movie_id>/", RatingDetailView.as_view(), name="rating-detail"),

    # -----------------------------------------------------------------------
    # Recommendations — protected
    # -----------------------------------------------------------------------
    path(
        "recommendations/user-based/",
        UserBasedRecommendationsView.as_view(),
        name="rec-user-based",
    ),
    path(
        "recommendations/item-based/",
        ItemBasedRecommendationsView.as_view(),
        name="rec-item-based",
    ),

    # -----------------------------------------------------------------------
    # Eval — protected (offline accuracy evaluation; JWT required)
    # -----------------------------------------------------------------------
    path(
        "eval/predict-rating/",
        EvalPredictRatingView.as_view(),
        name="eval-predict-rating",
    ),
]
