---
name: graph-service-layer
description: Service-layer architecture reference for the graph backend. Load when placing business logic, structuring service classes, isolating Cypher/graph access from views, or defining typed application errors — layer boundaries, dependency direction, and error taxonomy.
user-invocable: false
---

## Purpose

This skill defines the layering contract for the backend: an abstraction layer between Django views and the Neo4j driver that translates business requests into Cypher logic. It specifies where business logic lives, how the graph data layer is isolated from HTTP, and the typed error taxonomy crossing layer boundaries. It ties together `django-rest-framework` (HTTP edge), `neo4j-python-driver` (data layer), and `pydantic-validation` (boundary scrubbing).

---

## Layers and Dependency Direction

```
HTTP edge (DRF views/serializers)
        │  validated input only
        ▼
Service layer (business logic, recommendation rules)
        │  typed calls, plain data
        ▼
Graph repository (Cypher, sessions, driver)
        │
        ▼
      Neo4j
```

Dependencies point **downward only**. The service layer never imports DRF; the repository never imports the service layer. Views never touch the driver.

| Layer | Responsibility | Must NOT |
|---|---|---|
| View | Deserialise, call one service method, serialise | Contain rules or Cypher |
| Service | Recommendation/business logic, orchestration | Build HTTP responses, run Cypher |
| Repository | Cypher execution, result→dict mapping, error wrapping | Contain business rules |

Neither views nor serializers ever see a raw Cypher string — all query text stays in the repository.

---

## Service Class Shape

A service is a plain class depending on a repository, not on the driver. It always returns a consistent normalised structure (e.g. a list of movie dicts):

```python
# recommendations/services.py
from graph.repositories import MovieRepository, RatingRepository
from graph.errors import EntityNotFoundError


class RecommendationService:
    def __init__(
        self,
        movies: MovieRepository | None = None,
        ratings: RatingRepository | None = None,
    ) -> None:
        self._movies = movies or MovieRepository()
        self._ratings = ratings or RatingRepository()

    def recommend_for_user(self, user_id: int, limit: int, min_rating: float | None = None) -> list[dict]:
        if not self._ratings.user_exists(user_id):
            raise EntityNotFoundError(f"User {user_id} not found")

        candidates = self._ratings.collaborative_candidates(user_id, min_rating)
        ranked = self._rank(candidates)          # business rule lives here
        return ranked[:limit]

    def _rank(self, candidates: list[dict]) -> list[dict]:
        return sorted(candidates, key=lambda c: c["score"], reverse=True)
```

- Constructor injection of repositories enables testing without a live database.
- Ranking, filtering, eligibility rules — all business logic — live in the service.
- Use this layer to integrate Neo4j Graph Data Science (GDS) procedures when similarity or clustering metrics are required.

---

## Repository Shape

The repository owns all graph access and is the only layer that knows Cypher. Break multi-hop recommendation queries into readable, commented Cypher blocks:

```python
# graph/repositories.py
class MovieRepository:
    def get(self, movie_id: int) -> dict | None:
        ...  # session + execute_read + result mapping (see neo4j-python-driver skill)
```

Repositories return plain `dict`/`list`/primitives — never `Record`, `Result`, or driver objects — and wrap driver errors as typed `GraphServiceError` subclasses at the boundary.

---

## Error Taxonomy

A single hierarchy crosses layer boundaries — defined once, raised by service/repository, translated by the DRF exception handler:

```python
# graph/errors.py
class GraphServiceError(Exception):
    """Base for all graph-backed failures."""

class EntityNotFoundError(GraphServiceError):
    """A requested user/movie/node does not exist."""

class GraphUnavailableError(GraphServiceError):
    """Neo4j is unreachable or timed out."""
```

| Error | Raised by | HTTP mapping |
|---|---|---|
| `EntityNotFoundError` | Service (after existence check) | `404` |
| `GraphUnavailableError` | Repository (on `ServiceUnavailable`) | `502` / `503` |
| `GraphServiceError` | Repository (wrapping `Neo4jError`) | `502` |
| Pydantic/DRF `ValidationError` | Boundary | `400` |

Raw `neo4j.exceptions.*` never escape the repository. The view never catches these — translation is centralised in the exception handler.

---

## Boundaries

- Business logic lives **only** in the service layer.
- Cypher lives **only** in repositories.
- Views are thin: validate → one service call → serialise.
- Every cross-layer failure is a typed `GraphServiceError` subclass (or a validation error) — never a raw driver/Cypher exception.
- Dependencies flow downward; lower layers never import upper layers.
