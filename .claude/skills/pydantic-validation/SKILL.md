---
name: pydantic-validation
description: Pydantic validation reference for input scrubbing in the backend. Load when defining request/query schemas, coercing and constraining external inputs, or validating payloads before they reach the service or graph layer — BaseModel, Field constraints, validators, and error surfacing.
user-invocable: false
---

## Purpose

This skill covers Pydantic v2 models used to strictly validate and coerce **external inputs** before they reach business logic or the Neo4j driver. Every value originating outside the process — query params, request bodies, path-derived ids — passes through a Pydantic model at the boundary. It complements `django-rest-framework` (HTTP wiring) and `graph-service-layer` (consumer of validated data).

---

## Schema Definition

Inherit from `BaseModel`. Use specific types (`int`, `str`, `float`, `UUID`) — never `Any`. Constrain at the schema with `Field`, not in service code:

```python
# recommendations/schemas.py
from pydantic import BaseModel, Field, field_validator


class RatingPayload(BaseModel):
    user_id: int = Field(gt=0)
    movie_id: int = Field(gt=0)
    rating: float = Field(ge=1.0, le=5.0)
    timestamp: int = Field(gt=0)

    @field_validator("rating")
    @classmethod
    def rating_half_step(cls, v: float) -> float:
        if (v * 2) % 1 != 0:
            raise ValueError("rating must be in 0.5 increments")
        return v
```

| Constraint | `Field` argument |
|---|---|
| Numeric bounds | `gt`, `ge`, `lt`, `le` |
| String length | `min_length`, `max_length` |
| Pattern | `pattern=r"..."` |
| Default | `default=...` |
| Optional | type `T \| None` + `default=None` |

Required fields without a default are enforced automatically — a missing field fails validation before the request reaches the recommendation engine.

---

## Validation at the Boundary

Construct the model from raw input; Pydantic coerces and validates in one step. Validated data flows onward and is never re-checked downstream:

```python
from pydantic import ValidationError
from rest_framework.exceptions import ValidationError as DRFValidationError


def parse_payload(raw: dict) -> RatingPayload:
    try:
        return RatingPayload(**raw)
    except ValidationError as exc:
        raise DRFValidationError(detail=exc.errors()) from exc
```

- `Model(**raw)` performs type coercion (`"5"` → `5`) and constraint checks together.
- A `pydantic.ValidationError` at the boundary is translated to a DRF `ValidationError` so the exception handler returns a structured `400`.
- Never call `model_construct()` on untrusted input — it skips validation.

---

## Consuming Validated Data

Pass the model (or its dict form) into the service layer. Access by attribute:

```python
payload = parse_payload(request.data)
RatingService().record_rating(**payload.model_dump())
```

| Need | API |
|---|---|
| Field access | `model.rating` |
| Plain dict | `model.model_dump()` |
| Dict excluding unset | `model.model_dump(exclude_unset=True)` |
| JSON-safe dict | `model.model_dump(mode="json")` |

---

## Error Shape

`ValidationError.errors()` yields a list of `{loc, msg, type}` entries. Surface this structure (not a flattened string) so the client can map errors to fields. The DRF exception handler renders it under the standard `{"error": {...}}` envelope.

---

## Boundaries

- Every external input is validated by a Pydantic model **before** reaching the service or graph layer.
- Constraints live on the schema — service and data layers assume already-valid input.
- No business logic in validators; a validator only accepts/rejects/coerces a value.
- Never pass unvalidated `request.data` past the boundary.
