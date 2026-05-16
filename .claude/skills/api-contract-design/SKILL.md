---
name: api-contract-design
description: API contract design methodology. Load when producing the API contracts section — specifying every endpoint with method, path, auth, request shape, success response, and all error responses.
user-invocable: false
---

## Purpose

An API contract is the **single source of truth** that the backend implements and the frontend calls against. A contract is only useful if it is complete and unambiguous — partial contracts create integration bugs that appear only when the two sides meet.

---

## Design from features, not from convention

Before specifying any endpoint, answer this question: **which feature in the design document uses this endpoint?**

Every endpoint must trace to a specific feature or user interaction defined in the design. If no feature uses it, it does not belong in the contracts — regardless of how natural or conventional it might seem for the resource type.

Do not add endpoints speculatively:
- No "might be useful later" endpoints
- No data analysis or reporting endpoints unless a feature explicitly requires them
- No history or audit retrieval endpoints unless a UI surface explicitly presents them
- No bulk operations unless a feature requires bulk input or bulk display

The contract set for a resource is sized by what the application's features actually need — not by what a complete CRUD API for that resource type would conventionally include.

The correct process for each resource:
1. Read the UI design and identify every screen or interaction that touches this resource
2. For each interaction, determine what the frontend must send and what it must receive
3. From that, derive the minimum endpoint set and field set that serves every interaction
4. Nothing more

---

## Completeness requirement

Every endpoint that does belong in the contracts must be fully specified. An endpoint with any element missing is not a contract — it is a draft.

### 1. HTTP method
State the method: `GET`, `POST`, `PUT`, `PATCH`, or `DELETE`.

- `GET` — read; no side effects; safe to repeat
- `POST` — create a new resource; not idempotent
- `PUT` — replace a resource in full; idempotent
- `PATCH` — partial update; idempotent when applied to the same state
- `DELETE` — remove a resource; idempotent

### 2. Path
State the full path including path parameters. Name path parameters descriptively (e.g. `/resources/:resourceId`). Consistent naming across endpoints is required — if the parameter represents the same concept, it has the same name everywhere.

### 3. Authentication requirement
State one of:
- **Public** — no token required
- **Authenticated** — requires a valid, non-expired token per the authentication design

There is no middle ground. If an endpoint requires authentication, it requires it on every request.

### 4. Request shape
Specify every input the endpoint accepts:

**Path parameters** — name, type, constraints (required by definition)

**Query parameters** — name, type, default value, optional or required; for list endpoints, pagination and filter/sort parameters must conform to the cross-cutting contracts

**Request body** (for POST/PUT/PATCH) — every field with:
- Name
- Type
- Required or optional
- Validation constraints (min/max length, format, allowed values, etc.)

No implicit fields. If a field is accepted, it is in the contract. If it is not in the contract, it must not be relied upon.

### 5. Success response
Specify:
- HTTP status code
- Response body — every field with name and type, wrapped in the envelope from cross-cutting contracts
- For list endpoints, pagination metadata per cross-cutting contracts

### 6. Error responses
Enumerate every expected error condition for this endpoint. For each:
- HTTP status code
- Error code from the cross-cutting contracts taxonomy
- Brief description of when this error is returned

At minimum, cover:
- Request validation failure (if the endpoint has a request body or required parameters)
- Authentication failure (if the endpoint is authenticated)
- Not-found (if the endpoint operates on a specific resource by ID)
- Conflict (if the operation could violate a uniqueness constraint)
- Server error (always)

---

## Organisation and output format

Group endpoints by resource. Within a resource: list → get → create → update → delete (only those a feature requires).

Present each endpoint as a compact block — not prose paragraphs:

```
### POST /resources
Auth: Public | Authenticated
Body: field (type, required/optional, constraints) — one line per field
Response 201: { data: { ...fields } }
Errors: 400 VALIDATION_ERROR, 409 CONFLICT, 500 SERVER_ERROR
```

Every contract must conform to the cross-cutting contracts:
- List endpoints use the agreed pagination shape
- Error responses use codes from the agreed taxonomy
- Response bodies use the agreed envelope structure

Deviations must be flagged and justified on one line.
