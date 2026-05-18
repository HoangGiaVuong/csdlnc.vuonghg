"""
Authentication views — Neo4j-only, no Django ORM (HLD §5, §6.1).

Public endpoints (AllowAny):
  POST /api/v1/auth/register/  — register a new account into Neo4j
  POST /api/v1/auth/login/     — issue JWT access + refresh pair
  POST /api/v1/auth/refresh/   — exchange refresh token for a new access token

No Django auth, no ORM, no for_user().  JWT tokens are constructed manually
with a custom `userId` claim via SimpleJWT token classes.

Frontend contract (must not change):
  Login 200:   { "data": { "access": str, "refresh": str, "userId": int } }
  Register 201: { "data": { "userId": int, "username": str } }
  Refresh 200: { "data": { "access": str } }

Error contract (HLD §4.4):
  400 VALIDATION_ERROR       — missing/invalid fields
  401 AUTHENTICATION_ERROR   — bad credentials or invalid/expired token
  409 CONFLICT               — duplicate username on register
  500 SERVER_ERROR           — graph or other internal failure
"""

from __future__ import annotations

import logging

from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from api.serializers import LoginSerializer, RefreshTokenSerializer, RegisterSerializer
from services.auth import AuthService
from services.errors import AuthenticationError, ConflictError

logger = logging.getLogger(__name__)


def _build_token_pair(user_id: int) -> tuple[str, str]:
    """
    Construct a SimpleJWT access + refresh pair carrying a custom `userId` claim.

    Uses RefreshToken() (not RefreshToken.for_user) — no ORM lookup.
    The `userId` claim is injected into BOTH the refresh token payload AND
    the access token payload so that:
      - The refresh endpoint can propagate userId into newly issued access tokens.
      - The custom auth class can extract userId from the access token.

    Returns (access_str, refresh_str).
    """
    refresh = RefreshToken()
    refresh["userId"] = user_id
    access = refresh.access_token
    # access_token inherits the refresh payload; userId is already present.
    return str(access), str(refresh)


class RegisterView(APIView):
    """
    POST /api/v1/auth/register/

    Creates a Neo4j User node with a hashed password via AuthService.

    Request body: { "username": str, "password": str }
    Success (201): { "data": { "userId": int, "username": str } }
    Errors: 400 VALIDATION_ERROR, 409 CONFLICT, 500 SERVER_ERROR
    """

    permission_classes = [AllowAny]

    def post(self, request: Request) -> Response:
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        username: str = serializer.validated_data["username"]
        password: str = serializer.validated_data["password"]

        # AuthService hashes the password, calls CredentialRepository,
        # maps GraphDuplicateUsernameError → ConflictError.
        result = AuthService().register(username=username, password=password)

        logger.info(
            "Registration successful: userId=%d username=%s",
            result["userId"],
            result["username"],
        )

        return Response({"data": result}, status=status.HTTP_201_CREATED)


class LoginView(APIView):
    """
    POST /api/v1/auth/login/

    Authenticates credentials via AuthService (Neo4j lookup + hash verification)
    and issues a manually-constructed JWT access + refresh pair.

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

        # AuthService raises AuthenticationError on bad credentials (same error
        # for unknown username and wrong password — prevents user enumeration).
        auth_result = AuthService().authenticate(username=username, password=password)
        user_id: int = auth_result["userId"]

        access_str, refresh_str = _build_token_pair(user_id)

        return Response(
            {
                "data": {
                    "access": access_str,
                    "refresh": refresh_str,
                    "userId": user_id,
                }
            },
            status=status.HTTP_200_OK,
        )


class TokenRefreshView(APIView):
    """
    POST /api/v1/auth/refresh/

    Exchanges a valid refresh token for a new access token, preserving the
    `userId` claim.  No ORM lookup — identity is carried entirely in the token.

    Request body: { "refresh": str }
    Success (200): { "data": { "access": str } }
    Errors: 400 VALIDATION_ERROR, 401 AUTHENTICATION_ERROR
    """

    permission_classes = [AllowAny]

    def post(self, request: Request) -> Response:
        serializer = RefreshTokenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        raw_refresh: str = serializer.validated_data["refresh"]

        try:
            refresh = RefreshToken(raw_refresh)
        except TokenError as exc:
            # Invalid, expired, or tampered refresh token.
            # Raise AuthenticationError so the exception handler maps it to
            # 401 AUTHENTICATION_ERROR (HLD §4.4).
            raise AuthenticationError("Refresh token is invalid or expired.") from exc

        user_id = refresh.get("userId")
        if user_id is None:
            raise AuthenticationError(
                "Refresh token payload is missing the required userId claim."
            )

        # Issue a new access token preserving the userId claim.
        new_access = refresh.access_token
        # access_token inherits the refresh payload; userId is already present.

        return Response(
            {"data": {"access": str(new_access)}},
            status=status.HTTP_200_OK,
        )
