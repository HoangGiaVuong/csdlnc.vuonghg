---
name: django-auth-jwt
description: JWT authentication reference for the Django backend. Load when implementing login/refresh endpoints, token issuance/validation, or securing API routes — SimpleJWT configuration, token serializers, permission classes, and request.user wiring.
user-invocable: false
---

## Purpose

This skill covers stateless JSON Web Token authentication for the backend, built on `djangorestframework-simplejwt`, used to support personalised user recommendations. It specifies how tokens are issued, validated, and how routes are secured. It complements `django-rest-framework` (view/serializer conventions).

---

## Configuration

SimpleJWT is wired as the default authentication class so every view is authenticated unless explicitly opened. Do not use Django sessions — rely exclusively on the `Authorization: Bearer <token>` header:

```python
# config/settings.py
from datetime import timedelta

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "AUTH_HEADER_TYPES": ("Bearer",),
}
```

`rest_framework_simplejwt` must be in `INSTALLED_APPS`. The signing key derives from `SECRET_KEY` — never hardcode a JWT secret in source.

---

## Token Endpoints

Use SimpleJWT's built-in views; override the serializer only to add the minimal claim set. Store only the `user_id`/`username` in the payload — never passwords, emails, or other sensitive data:

```python
# accounts/views.py
from rest_framework_simplejwt.views import TokenObtainPairView
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer


class MovieTokenObtainPairSerializer(TokenObtainPairSerializer):
    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token["username"] = user.username
        return token


class LoginView(TokenObtainPairView):
    serializer_class = MovieTokenObtainPairSerializer
```

```python
# accounts/urls.py
from django.urls import path
from accounts.views import LoginView
from rest_framework_simplejwt.views import TokenRefreshView

urlpatterns = [
    path("auth/login/", LoginView.as_view(), name="login"),
    path("auth/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
]
```

| Endpoint | Body | Returns |
|---|---|---|
| `POST /api/v1/auth/login/` | `username`, `password` | `access`, `refresh` |
| `POST /api/v1/auth/refresh/` | `refresh` | `access` |

---

## Securing Routes

Authentication is global (default `IsAuthenticated`). Two override patterns:

**Open a public endpoint:**

```python
from rest_framework.permissions import AllowAny

class HealthView(APIView):
    permission_classes = [AllowAny]
```

**Restrict to the owning user:**

```python
from rest_framework.exceptions import PermissionDenied

class UserRecommendationsView(APIView):
    def get(self, request, user_id: int):
        if request.user.id != user_id:
            raise PermissionDenied("Cannot access another user's recommendations")
        ...
```

`PermissionDenied` → `403`, missing/invalid token → `401`, both shaped by the DRF exception handler. Never decode or compare JWTs manually in a view — the authentication class populates `request.user` and `request.auth`.

---

## Accessing the Authenticated User

| Need | Access |
|---|---|
| User object | `request.user` |
| User id (graph key) | `request.user.id` |
| Raw validated token | `request.auth` |

`request.user` is `AnonymousUser` on unauthenticated requests — `IsAuthenticated` rejects these before the view body runs, so view code may assume an authenticated user.

---

## Boundaries

- Credential storage, password hashing, and session handling are security-critical — never bypass Django's auth backend or store plaintext secrets.
- Token lifetimes and the signing key are configuration, not code constants.
- Do not implement custom crypto; rely on SimpleJWT for signing and verification.
