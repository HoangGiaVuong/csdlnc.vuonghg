"""
Django settings for the Movie Recommendation System backend.

Configuration is driven entirely by environment variables (HLD §8, .env.example).
No secrets appear in source.

Variables consumed (from .env.example):
  NEO4J_URI           — bolt://neo4j:7687
  NEO4J_USER          — neo4j
  NEO4J_PASSWORD      — <secret>
  DJANGO_SECRET_KEY   — <secret>
  DJANGO_DEBUG        — True|False
  JWT_ACCESS_TOKEN_LIFETIME_MINUTES   — 30
  JWT_REFRESH_TOKEN_LIFETIME_HOURS    — 24
"""

from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path

# ---------------------------------------------------------------------------
# Path
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# Core Django
# ---------------------------------------------------------------------------
SECRET_KEY: str = os.environ["DJANGO_SECRET_KEY"]

DEBUG: bool = os.environ.get("DJANGO_DEBUG", "False").lower() in ("true", "1", "yes")

ALLOWED_HOSTS: list[str] = os.environ.get("DJANGO_ALLOWED_HOSTS", "*").split(",")


# ---------------------------------------------------------------------------
# Installed apps
# ---------------------------------------------------------------------------
INSTALLED_APPS: list[str] = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    # Third-party
    "rest_framework",
    "rest_framework_simplejwt",
    # Local
    "graph.apps.GraphConfig",
    "api.apps.ApiConfig",
]


# ---------------------------------------------------------------------------
# Middleware
# ---------------------------------------------------------------------------
MIDDLEWARE: list[str] = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
]


# ---------------------------------------------------------------------------
# URL conf / WSGI / ASGI
# ---------------------------------------------------------------------------
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"


# ---------------------------------------------------------------------------
# Database — Django ORM not used for application data (graph is in Neo4j).
# A minimal SQLite database is configured so Django's auth machinery and
# SimpleJWT can persist users and tokens without requiring a Postgres service.
# ---------------------------------------------------------------------------
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}


# ---------------------------------------------------------------------------
# Neo4j connection (read by graph/connection.py)
# ---------------------------------------------------------------------------
NEO4J_URI: str = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER: str = os.environ.get("NEO4J_USER", "neo4j")
NEO4J_PASSWORD: str = os.environ.get("NEO4J_PASSWORD", "")


# ---------------------------------------------------------------------------
# Django REST Framework
# ---------------------------------------------------------------------------
REST_FRAMEWORK: dict = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
    "DEFAULT_PAGINATION_CLASS": None,
    # Single custom exception handler (HLD §6.3, Stage 5).
    # Maps all typed service/graph errors to the §4.4 taxonomy envelope.
    "EXCEPTION_HANDLER": "api.exception_handler.api_exception_handler",
}


# ---------------------------------------------------------------------------
# SimpleJWT
# ---------------------------------------------------------------------------
SIMPLE_JWT: dict = {
    "ACCESS_TOKEN_LIFETIME": timedelta(
        minutes=int(os.environ.get("JWT_ACCESS_TOKEN_LIFETIME_MINUTES", "30"))
    ),
    "REFRESH_TOKEN_LIFETIME": timedelta(
        hours=int(os.environ.get("JWT_REFRESH_TOKEN_LIFETIME_HOURS", "24"))
    ),
    "AUTH_HEADER_TYPES": ("Bearer",),
}


# ---------------------------------------------------------------------------
# Internationalisation (minimal — no i18n feature requirement)
# ---------------------------------------------------------------------------
LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = False
USE_TZ = True


# ---------------------------------------------------------------------------
# Static files (not served by this backend in the Compose setup)
# ---------------------------------------------------------------------------
STATIC_URL = "/static/"

# Default auto field
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
