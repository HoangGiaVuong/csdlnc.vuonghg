"""
Authentication views (HLD §5.4, §7.2).

Public endpoints — AllowAny permission:
  POST /api/v1/auth/register  — create Django user + Neo4j User node
  POST /api/v1/auth/login     — issue JWT access + refresh pair
  POST /api/v1/auth/refresh   — exchange refresh → new access (SimpleJWT built-in)

Logout is client-side only (PRD §1.5 out-of-scope); no server endpoint exists.

userId-from-token contract (HLD §5.3):
  Registration allocates a new userId (Django user PK).  On success the
  Neo4j User node is MERGE-d by that same userId so graph queries can anchor
  on it (HLD §2.7).

Neo4j User node creation on registration:
  This view calls graph.repositories.UserRepository.ensure_user_node(user_id)
  — a thin write that MERGE-s (User {userId: $userId}) in Neo4j.
  See AMBIGUITY NOTE in the summary: Stage 3 does not expose a dedicated
  UserRepository.ensure_user_node() method; we implement the minimal
  create-or-merge inline via the graph driver through a thin helper in
  api/graph_helpers.py to avoid adding business logic in the view.
"""

from __future__ import annotations

import logging

from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from rest_framework import status
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from api.graph_helpers import ensure_neo4j_user_node
from api.serializers import LoginSerializer, RegisterSerializer
from services.errors import ConflictError

logger = logging.getLogger(__name__)


class RegisterView(APIView):
    """
    POST /api/v1/auth/register

    Creates a Django auth user (credential storage) and MERGE-s the matching
    Neo4j User node (HLD §2.7).

    Request body: { "username": str, "password": str }
    Success (201): { "data": { "userId": int, "username": str } }
    Errors: 400 VALIDATION_ERROR, 409 CONFLICT
    """

    permission_classes = [AllowAny]

    def post(self, request: Request) -> Response:
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        username: str = serializer.validated_data["username"]
        password: str = serializer.validated_data["password"]

        # Check for duplicate username — raise ConflictError so the exception
        # handler maps it to 409 CONFLICT (§4.4).
        if User.objects.filter(username=username).exists():
            raise ConflictError(
                f"Username '{username}' is already taken."
            )

        # Create the Django auth user (credentials in Django, HLD §2.7)
        user = User.objects.create_user(username=username, password=password)

        # MERGE the Neo4j User node by userId (HLD §2.7, §5.3)
        ensure_neo4j_user_node(user_id=user.pk)

        logger.info("Registered new user: id=%d username=%s", user.pk, username)

        return Response(
            {"data": {"userId": user.pk, "username": user.username}},
            status=status.HTTP_201_CREATED,
        )


class LoginView(APIView):
    """
    POST /api/v1/auth/login

    Validates credentials and issues a JWT access + refresh token pair.

    Request body: { "username": str, "password": str }
    Success (200): { "data": { "access": str, "refresh": str, "userId": int } }
    Errors: 400 VALIDATION_ERROR, 401 AUTHENTICATION_ERROR
    """

    permission_classes = [AllowAny]

    def post(self, request: Request) -> Response:
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        username: str = serializer.validated_data["username"]
        password: str = serializer.validated_data["password"]

        # authenticate() returns None on bad credentials
        user = authenticate(request=request, username=username, password=password)
        if user is None:
            # Raise DRF AuthenticationFailed → handled as 401 AUTHENTICATION_ERROR
            from rest_framework.exceptions import AuthenticationFailed
            raise AuthenticationFailed("Invalid username or password.")

        # Issue a JWT pair via simplejwt
        refresh = RefreshToken.for_user(user)
        access = refresh.access_token

        return Response(
            {
                "data": {
                    "access": str(access),
                    "refresh": str(refresh),
                    "userId": user.pk,
                }
            },
            status=status.HTTP_200_OK,
        )
