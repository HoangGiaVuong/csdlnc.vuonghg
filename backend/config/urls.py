"""
Root URL configuration.

Stage 5 (API layer) will register all application endpoints here.
This minimal configuration is sufficient for Stage 3 (graph layer) and
allows the server to start and respond to requests.
"""

from django.urls import path

urlpatterns: list = [
    # Stage 5 will add:
    # path("api/v1/", include("api.urls")),
]
