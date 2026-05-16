"""
Root URL configuration.

Stage 5 (API layer): all application endpoints are mounted under /api/v1/.
"""

from django.urls import include, path

urlpatterns: list = [
    path("api/v1/", include("api.urls")),
]
