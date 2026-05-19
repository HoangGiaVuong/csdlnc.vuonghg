"""
API views package.

  auth.py            — RegisterView, LoginView (public)
  movies.py          — MovieListView, MovieDetailView, GenreListView (protected)
  ratings.py         — RatingsView (GET history / POST create), RatingDetailView (PUT/DELETE)
  recommendations.py — UserBasedRecommendationsView, ItemBasedRecommendationsView (protected)
  eval.py            — EvalPredictRatingView (protected; offline accuracy evaluation)
"""
