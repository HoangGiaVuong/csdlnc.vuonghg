"""
Django settings for the Movie Recommendation System backend.

Passwordless, Neo4j-only architecture (HLD §2.7, §5, §6.1, §8, NFR-6):
  - No relational database, no SQLite, no Django ORM.
  - DATABASES is empty — Django will not attempt any SQL connection.
  - DB-dependent apps (admin, auth, contenttypes, sessions) are removed.
  - No migrate step is needed or valid.
  - User identity lives on Neo4j User nodes: userId + username ONLY.
    NO credential, NO passwordHash is stored anywhere.
  - Login is passwordless username-only (HLD §5.1, NFR-6 dev/demo caveat).
  - JWT tokens are issued manually via SimpleJWT token classes with custom
    `userId` and `username` claims; validated by a custom DRF auth class
    (api.authentication).

Configuration is driven entirely by environment variables (.env.example).
No secrets appear in source.

Variables consumed:
  NEO4J_URI           — bolt://neo4j:7687
  NEO4J_USER          — neo4j
  NEO4J_PASSWORD      — <secret>
  DJANGO_SECRET_KEY   — <secret>
  DJANGO_DEBUG        — True|False
  JWT_ACCESS_TOKEN_LIFETIME_MINUTES   — 30
  JWT_REFRESH_TOKEN_LIFETIME_HOURS    — 24
  CORS_ALLOWED_ORIGINS — comma-separated list of allowed browser origins
                         (default: http://localhost:5173)

SECURITY CAVEAT (NFR-6): passwordless login = NO authentication of identity.
Any well-formed username is accepted.  Dev/demo ONLY — MUST NOT be deployed
to production, staging, or any publicly accessible environment.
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
# Installed apps — DB-dependent apps minimised (HLD §6.1, §10)
#
# django.contrib.contenttypes and django.contrib.auth are REGISTERED here
# solely to satisfy rest_framework_simplejwt's import graph: simplejwt/models.py
# performs a top-level `from django.contrib.auth import models` which
# transitively imports contenttypes.  Without registration django.setup()
# raises RuntimeError at startup.  These two apps are NEVER migrated, never
# queried, and produce no SQL traffic — DATABASES stays empty.
# contenttypes must appear BEFORE auth (auth depends on contenttypes).
#
# Removed (no use case here):
#   django.contrib.admin
#   django.contrib.sessions
#   rest_framework_simplejwt.token_blacklist
#
# Kept:
#   rest_framework         ← DRF; no DB requirement
#   rest_framework_simplejwt  ← JWT library; token classes used manually
#                               (no for_user, no blacklist, no ORM queries)
#   graph.apps.GraphConfig ← neo4j driver lifecycle + startup step
#   api.apps.ApiConfig     ← views, serializers, authentication class
# ---------------------------------------------------------------------------
INSTALLED_APPS: list[str] = [
    # Required to satisfy simplejwt's import graph (no DB use; contenttypes first)
    "django.contrib.contenttypes",
    "django.contrib.auth",
    # Third-party
    "corsheaders",
    "rest_framework",
    "rest_framework_simplejwt",
    # Local
    "graph.apps.GraphConfig",
    "api.apps.ApiConfig",
]


# ---------------------------------------------------------------------------
# Middleware — session/auth/message middleware removed (no DB, no sessions)
#
# CorsMiddleware MUST appear before CommonMiddleware (django-cors-headers
# requirement) and is placed first so CORS preflight OPTIONS responses are
# returned before any other middleware processes the request.
# ---------------------------------------------------------------------------
MIDDLEWARE: list[str] = [
    "corsheaders.middleware.CorsMiddleware",  # CORS — must be first (before CommonMiddleware)
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
]


# ---------------------------------------------------------------------------
# CORS — django-cors-headers (least-privilege, env-driven)
#
# SECURITY: explicit origin allowlist only — no CORS_ALLOW_ALL_ORIGINS.
# The SPA authenticates via Authorization: Bearer <jwt> header (no cookies),
# so CORS_ALLOW_CREDENTIALS is intentionally NOT set (defaults to False).
# Allowed request headers and methods are not broadened beyond library
# defaults, which already include Authorization, Content-Type, GET, POST,
# PUT, DELETE, OPTIONS — exactly what this API uses.
#
# CORS_ALLOWED_ORIGINS env var: comma-separated browser origins, e.g.:
#   CORS_ALLOWED_ORIGINS=http://localhost:5173,http://192.168.1.x:5173
# Default (safe for local development): http://localhost:5173
# ---------------------------------------------------------------------------
_cors_origins_raw: str = os.environ.get(
    "CORS_ALLOWED_ORIGINS", "http://localhost:5173"
)
CORS_ALLOWED_ORIGINS: list[str] = [
    origin.strip() for origin in _cors_origins_raw.split(",") if origin.strip()
]
# CORS_ALLOW_ALL_ORIGINS is intentionally absent (never set to True).
# CORS_ALLOW_CREDENTIALS is intentionally absent (defaults to False; JWT
# header auth requires no credentials/cookies).


# ---------------------------------------------------------------------------
# URL conf / WSGI / ASGI
# ---------------------------------------------------------------------------
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"


# ---------------------------------------------------------------------------
# Database — EMPTY: Neo4j is the only datastore (HLD §2.7, §6.1, §8)
#
# Django will not attempt any SQL connection.  `python manage.py check`
# and gunicorn start without a DB.  No `migrate` is needed or valid.
# ---------------------------------------------------------------------------
DATABASES: dict = {}


# ---------------------------------------------------------------------------
# Neo4j connection (read by graph/connection.py)
# ---------------------------------------------------------------------------
NEO4J_URI: str = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER: str = os.environ.get("NEO4J_USER", "neo4j")
NEO4J_PASSWORD: str = os.environ.get("NEO4J_PASSWORD", "")


# ---------------------------------------------------------------------------
# Recommendation engine default (HLD §6.5.5, §10.9)
#
# Controls which CF engine is used when the ?engine= query param is absent.
# 'optimized' — GDS precomputed SIMILAR_TO / SIMILAR_TO_ITEM edges (default;
#               NFR-1 ≤500ms p95 responsible path; requires GDS plugin).
# 'baseline'  — on-demand Jaccard multi-hop CF (no GDS dependency).
#
# Override via environment variable, e.g.:
#   DEFAULT_RECOMMENDATION_ENGINE=baseline
# ---------------------------------------------------------------------------
DEFAULT_RECOMMENDATION_ENGINE: str = os.environ.get(
    "DEFAULT_RECOMMENDATION_ENGINE", "optimized"
)


# ---------------------------------------------------------------------------
# Django REST Framework
# ---------------------------------------------------------------------------
REST_FRAMEWORK: dict = {
    # Custom auth class: validates JWT via SimpleJWT AccessToken (no ORM),
    # extracts `userId` claim, sets request.user to AuthenticatedUser.
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "api.authentication.Neo4jJWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
    "DEFAULT_PAGINATION_CLASS": None,
    # Single custom exception handler (HLD §6.3).
    # Maps all typed service/graph errors to the §4.4 taxonomy envelope.
    "EXCEPTION_HANDLER": "api.exception_handler.api_exception_handler",
}


# ---------------------------------------------------------------------------
# SimpleJWT — token library configuration
#
# Tokens are constructed MANUALLY (RefreshToken(), AccessToken()) with custom
# `userId` and `username` claims.  for_user() is never called (no Django user
# model).  Signing uses SECRET_KEY (env-driven).  Lifetimes from env.
# ---------------------------------------------------------------------------
SIMPLE_JWT: dict = {
    "ACCESS_TOKEN_LIFETIME": timedelta(
        minutes=int(os.environ.get("JWT_ACCESS_TOKEN_LIFETIME_MINUTES", "30"))
    ),
    "REFRESH_TOKEN_LIFETIME": timedelta(
        hours=int(os.environ.get("JWT_REFRESH_TOKEN_LIFETIME_HOURS", "24"))
    ),
    "AUTH_HEADER_TYPES": ("Bearer",),
    # Signing key derives from Django SECRET_KEY (default behaviour).
    # SIGNING_KEY is not overridden — SimpleJWT uses settings.SECRET_KEY.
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


# ---------------------------------------------------------------------------
# Logging — route graph/services app loggers to stdout at INFO so that
# recommendation query-timing lines (logger.info in graph/repositories.py)
# appear in `docker compose logs backend`.  Django and neo4j driver stay at
# WARNING to avoid noise.
#
# DJANGO_LOG_LEVEL env (default INFO) controls the graph/services level only.
# ---------------------------------------------------------------------------
_app_log_level: str = os.environ.get("DJANGO_LOG_LEVEL", "INFO").upper()

LOGGING: dict = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "concise": {
            "format": "%(asctime)s %(levelname)s %(name)s %(message)s",
            "datefmt": "%Y-%m-%dT%H:%M:%S",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "stream": "ext://sys.stdout",
            "formatter": "concise",
            "level": "INFO",
        },
    },
    "loggers": {
        # Application loggers — recommendation timing INFO lines surface here
        "graph": {
            "handlers": ["console"],
            "level": _app_log_level,
            "propagate": False,
        },
        "services": {
            "handlers": ["console"],
            "level": _app_log_level,
            "propagate": False,
        },
        # Django framework — WARNING only; no request-level spam
        "django": {
            "handlers": ["console"],
            "level": "WARNING",
            "propagate": False,
        },
        # Neo4j driver — WARNING only; no internal protocol chatter
        "neo4j": {
            "handlers": ["console"],
            "level": "WARNING",
            "propagate": False,
        },
        # urllib3 used by neo4j driver — suppress INFO/DEBUG noise
        "urllib3": {
            "handlers": ["console"],
            "level": "WARNING",
            "propagate": False,
        },
    },
}
