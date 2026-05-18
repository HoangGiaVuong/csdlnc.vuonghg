"""
Authentication views — passwordless username-only, Neo4j-only (HLD §5, §6.1).

Public endpoints (AllowAny):
  POST /api/v1/auth/login/     — passwordless login: {username} → tokens
  POST /api/v1/auth/register/  — alias of login (same behaviour, same handler)
  POST /api/v1/auth/refresh/   — exchange refresh token for a new access token

No Django auth, no ORM, no password, no credential, no for_user().
JWT tokens are constructed manually with custom `userId` (and `username`)
claims via SimpleJWT token classes (HLD §5.1).

Frontend contract (must not change):
  Login/Register 200:  { "data": { "access": str, "refresh": str,
                                   "userId": int, "username": str } }
  Refresh 200:         { "data": { "access": str } }

Error contract (HLD §4.4):
  400 VALIDATION_ERROR     — missing/blank/malformed username (§5.1 rule)
  401 AUTHENTICATION_ERROR — invalid/expired token on protected routes
                             (NOT raised here — this is a public endpoint)
  500 SERVER_ERROR         — graph or other internal failure

SECURITY CAVEAT (HLD §5.1, NFR-6, dev/demo ONLY):
  Any well-formed username is accepted immediately without credential check.
  This MUST NOT be deployed to production or publicly accessible environments.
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

from api.serializers import LoginSerializer, RefreshTokenSerializer
from services.auth import AuthService
from services.errors import AuthenticationError

logger = logging.getLogger(__name__)


def _build_token_pair(user_id: int, username: str) -> tuple[str, str]:
    """
    Construct a SimpleJWT access + refresh pair carrying custom claims.

    Injects `userId` (int) and `username` (str) into BOTH the refresh token
    payload AND the access token payload so that:
      - The refresh endpoint can propagate userId into newly issued access tokens.
      - The custom auth class can extract userId from the access token.

    Uses RefreshToken() (not RefreshToken.for_user) — no ORM lookup.

    Returns (access_str, refresh_str).
    """
    refresh = RefreshToken()
    refresh["userId"] = user_id
    refresh["username"] = username
    access = refresh.access_token
    # access_token inherits the refresh payload; userId and username are already present.
    return str(access), str(refresh)


class LoginView(APIView):
    """
    POST /api/v1/auth/login/

    Passwordless username-only login (HLD §5.1).

    Request body: { "username": str }
    Success (200): { "data": { "access": str, "refresh": str,
                                "userId": int, "username": str } }
    Errors: 400 VALIDATION_ERROR (missing/malformed username), 500 SERVER_ERROR

    SECURITY CAVEAT: no credential is checked.  Any well-formed username is
    accepted and immediately provisioned (new) or matched (existing).
    Dev/demo ONLY — MUST NOT be deployed publicly.
    """

    permission_classes = [AllowAny]

    def post(self, request: Request) -> Response:
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        username: str = serializer.validated_data["username"]

        auth_result = AuthService().login(username=username)
        user_id: int = auth_result["userId"]
        resolved_username: str = auth_result["username"]

        access_str, refresh_str = _build_token_pair(
            user_id=user_id, username=resolved_username
        )

        logger.info(
            "LoginView: issued tokens for userId=%d username=%s",
            user_id,
            resolved_username,
        )

        return Response(
            {
                "data": {
                    "access": access_str,
                    "refresh": refresh_str,
                    "userId": user_id,
                    "username": resolved_username,
                }
            },
            status=status.HTTP_200_OK,
        )


class RegisterView(APIView):
    """
    POST /api/v1/auth/register/

    Compatibility alias of LoginView — identical behaviour (HLD §5.1).

    First username-only login implicitly establishes the account; there is
    no distinct registration step.  This endpoint exists only for frontend
    compatibility and is a behavioural no-op redirect to login logic.

    Request body: { "username": str }
    Success (200): { "data": { "access": str, "refresh": str,
                                "userId": int, "username": str } }
    Errors: 400 VALIDATION_ERROR (missing/malformed username), 500 SERVER_ERROR
    """

    permission_classes = [AllowAny]

    def post(self, request: Request) -> Response:
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        username: str = serializer.validated_data["username"]

        auth_result = AuthService().register(username=username)
        user_id: int = auth_result["userId"]
        resolved_username: str = auth_result["username"]

        access_str, refresh_str = _build_token_pair(
            user_id=user_id, username=resolved_username
        )

        logger.info(
            "RegisterView (alias): issued tokens for userId=%d username=%s",
            user_id,
            resolved_username,
        )

        return Response(
            {
                "data": {
                    "access": access_str,
                    "refresh": refresh_str,
                    "userId": user_id,
                    "username": resolved_username,
                }
            },
            status=status.HTTP_200_OK,
        )


class TokenRefreshView(APIView):
    """
    POST /api/v1/auth/refresh/

    Exchanges a valid refresh token for a new access token, preserving the
    `userId` claim.  No ORM lookup — identity is carried entirely in the token.
    No credential recheck, no get-or-create re-run (HLD §5.2).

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
        # access_token inherits the refresh payload; userId is already present.
        new_access = refresh.access_token

        return Response(
            {"data": {"access": str(new_access)}},
            status=status.HTTP_200_OK,
        )
