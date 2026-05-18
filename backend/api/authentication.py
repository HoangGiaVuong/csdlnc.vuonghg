"""
Custom DRF authentication class — Neo4j-backed JWT authentication.

Validates the Bearer access token using SimpleJWT's AccessToken class (no ORM),
extracts the `userId` claim, and attaches a lightweight authenticated principal
to request.user.

The principal (AuthenticatedUser) exposes:
  .pk          — int userId (used by movies.py, ratings.py, recommendations.py
                 which call request.user.pk — kept unchanged to avoid touching
                 any working graph/recommendation code)
  .userId      — int userId (HLD §5.5 contract; same value as .pk)
  .is_authenticated — True

No Django ORM user lookup occurs.  The token's `userId` claim is the sole
source of the authenticated identity.

Error path: missing/invalid/expired token → DRF AuthenticationFailed
→ exception_handler maps it to 401 AUTHENTICATION_ERROR envelope.
"""

from __future__ import annotations

from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.tokens import AccessToken


class AuthenticatedUser:
    """
    Lightweight principal set on request.user after successful token validation.

    Exposes the minimum interface required by:
      - views/movies.py:           request.user.pk
      - views/ratings.py:          request.user.pk
      - views/recommendations.py:  request.user.pk
      - HLD §5.5 contract:         request.user.userId

    .pk and .userId are the same value (the JWT userId claim as an int).
    is_authenticated is always True — DRF's IsAuthenticated permission class
    checks this attribute before allowing the request to proceed.
    """

    def __init__(self, user_id: int) -> None:
        self._user_id = user_id

    @property
    def pk(self) -> int:
        """Used by existing views: request.user.pk."""
        return self._user_id

    @property
    def userId(self) -> int:
        """HLD §5.5 contract: request.user.userId."""
        return self._user_id

    @property
    def id(self) -> int:
        """Alias; some DRF permission classes check request.user.id."""
        return self._user_id

    @property
    def is_authenticated(self) -> bool:
        return True

    def __str__(self) -> str:
        return f"AuthenticatedUser(userId={self._user_id})"


class Neo4jJWTAuthentication(BaseAuthentication):
    """
    DRF authentication class that validates a SimpleJWT access token without
    any Django ORM or database involvement.

    Token validation steps:
      1. Parse the Authorization header for a Bearer token.
      2. Instantiate AccessToken(raw_token) — SimpleJWT validates signature,
         expiry, and token_type claim against DJANGO_SECRET_KEY / SIMPLE_JWT config.
      3. Extract the `userId` claim from the validated payload.
      4. Attach an AuthenticatedUser principal to request.user.

    On any failure (missing header, bad/expired/malformed token):
      raises rest_framework.exceptions.AuthenticationFailed
      → exception_handler maps it to 401 AUTHENTICATION_ERROR.
    """

    keyword = "Bearer"

    def authenticate(self, request):
        """
        Returns (AuthenticatedUser, token_payload) on success,
        None if no Authorization header is present (DRF then tries the next
        authentication class or falls through to anonymous),
        raises AuthenticationFailed on a malformed/invalid/expired token.
        """
        auth_header = request.META.get("HTTP_AUTHORIZATION", "")
        if not auth_header:
            return None

        parts = auth_header.split()
        if len(parts) != 2 or parts[0].lower() != self.keyword.lower():
            return None

        raw_token = parts[1]

        try:
            validated_token = AccessToken(raw_token)
        except (TokenError, InvalidToken) as exc:
            raise AuthenticationFailed(
                "Token is invalid or expired."
            ) from exc

        user_id = validated_token.get("userId")
        if user_id is None:
            raise AuthenticationFailed(
                "Token payload is missing the required userId claim."
            )

        try:
            user_id = int(user_id)
        except (TypeError, ValueError) as exc:
            raise AuthenticationFailed(
                "Token userId claim is not a valid integer."
            ) from exc

        principal = AuthenticatedUser(user_id=user_id)
        return (principal, validated_token)

    def authenticate_header(self, request) -> str:
        """Returned in WWW-Authenticate header on 401 responses."""
        return f'{self.keyword} realm="api"'
