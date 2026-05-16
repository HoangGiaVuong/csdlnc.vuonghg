---
name: django-rest-framework
description: Django REST Framework API reference for backend implementation. Load when writing Serializers, Views, ViewSets, routers, or API endpoints — APIView vs generics, serializer validation, request data access, response shaping, and pagination.
user-invocable: false
---

## Purpose

This skill covers the Django REST Framework (DRF) API patterns used throughout the backend. It specifies the exact DRF classes and conventions for exposing the graph recommendation services over HTTP. It complements `graph-service-layer` (business logic placement) and `pydantic-validation` (input scrubbing).

---

## App and URL Wiring

Routers and routes are registered under a versioned API prefix:

```python
# config/urls.py
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from movies.views import MovieViewSet

router = DefaultRouter()
router.register(r"movies", MovieViewSet, basename="movie")

urlpatterns = [
    path("api/v1/", include(router.urls)),
    path("api/v1/recommendations/", include("recommendations.urls")),
]
```

`rest_framework` must be in `INSTALLED_APPS`. Global config lives in the `REST_FRAMEWORK` settings dict (default authentication, pagination, exception handler).

---

## Views — APIView vs Generics

Use the **lowest-power view** that satisfies the endpoint. Because data lives in Neo4j (not the ORM), prefer `APIView` with explicit service calls over `ModelViewSet`:

| Endpoint shape | Use |
|---|---|
| Custom action over a service call | `APIView` |
| Standard list/retrieve over a source | `ListAPIView` / `RetrieveAPIView` |
| Full CRUD resource | `ViewSet` |

```python
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from recommendations.services import RecommendationService
from recommendations.serializers import RecommendationQuerySerializer, MovieSerializer


class UserRecommendationsView(APIView):
    def get(self, request, user_id: int) -> Response:
        query = RecommendationQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)

        movies = RecommendationService().recommend_for_user(
            user_id=user_id,
            limit=query.validated_data["limit"],
        )
        return Response(
            {"data": MovieSerializer(movies, many=True).data},
            status=status.HTTP_200_OK,
        )
```

**The view is thin.** It deserialises input, calls one service method, serialises the result. No Cypher, no business rules in the view.

---

## Serializers

Serializers do **validation and shaping only** — never database access or recommendation logic.

```python
from rest_framework import serializers


class RecommendationQuerySerializer(serializers.Serializer):
    limit = serializers.IntegerField(min_value=1, max_value=50, default=10)
    min_rating = serializers.FloatField(min_value=0.0, max_value=5.0, required=False)


class MovieSerializer(serializers.Serializer):
    movie_id = serializers.IntegerField()
    title = serializers.CharField()
    genres = serializers.ListField(child=serializers.CharField())
    score = serializers.FloatField(required=False)
```

- Use plain `serializers.Serializer` (not `ModelSerializer`) — there is no ORM model behind graph data. Never return raw Neo4j driver dicts directly.
- `is_valid(raise_exception=True)` converts validation failures into a `400` via the exception handler.
- Read through `serializer.validated_data` only — never re-read `request.data` after validation.

---

## Request Data Access

| Data location | Access pattern |
|---|---|
| Path parameters | view kwargs, e.g. `user_id` argument |
| Query string | `request.query_params` |
| Request body | `request.data` (parsed by DRF) |
| Authenticated user | `request.user` (set by auth class) |

Always pass `request.query_params` / `request.data` into a serializer; never consume raw request data downstream.

---

## Response Shaping

All successful responses use a consistent envelope, with status from `rest_framework.status` constants (never integer literals):

- Single object → `{"data": {...}}`, status `200`
- Collection → `{"data": [...]}`, status `200`
- Created resource → `{"data": {...}}`, status `201`
- No body → status `204`

---

## Error Handling

Views never build error responses by hand. Service-layer exceptions are translated by a custom exception handler registered in settings:

```python
# config/exception_handler.py
from rest_framework.views import exception_handler
from rest_framework.response import Response

from graph.errors import GraphServiceError, EntityNotFoundError


def api_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is not None:
        return response  # DRF-native (validation, auth) already shaped

    if isinstance(exc, EntityNotFoundError):
        return Response({"error": {"code": "NOT_FOUND", "message": str(exc)}}, status=404)
    if isinstance(exc, GraphServiceError):
        return Response({"error": {"code": "GRAPH_ERROR", "message": str(exc)}}, status=502)
    return None  # fall through to Django 500
```

Register via `REST_FRAMEWORK = {"EXCEPTION_HANDLER": "config.exception_handler.api_exception_handler"}`. Raw Cypher / driver errors must already be wrapped as typed `GraphServiceError` subclasses before reaching here.

---

## Pagination

Configure a default page size in the `REST_FRAMEWORK` settings dict for list endpoints over large result sets. Recommendation endpoints cap results at the service layer (`limit` validated `<= 50`); never return unbounded collections.
