---
name: backend-test-planning
description: Backend test plan methodology. Load when planning backend tests — concise endpoint coverage table, route vs service split rule, and default scope focused on core feature verification.
user-invocable: false
---

## Purpose

This skill covers how to plan backend test coverage. The default output is a **concise table** — not verbose scenario blocks. Apply it when writing the backend section of the test plan.

---

## Default Coverage Per Endpoint

For each API endpoint, plan **happy path + key error cases only** by default. Do not enumerate all 8 possible scenarios unless the developer asks for comprehensive coverage.

**Default (concise):**

| # | Endpoint | Scenario | Expected |
|---|---|---|---|
| 1 | POST /api/auth/register | Valid email + password | 201, returns `{ data: { id, email, token } }` |
| 2 | POST /api/auth/register | Duplicate email | 409 CONFLICT |
| 3 | POST /api/auth/register | Invalid body | 400 VALIDATION_ERROR |

**Comprehensive (only if requested):** Add auth failures (401), forbidden (403), not-found (404), and server error (500) scenarios per endpoint.

---

## Route vs Service Split

Route tests and service tests cover different concerns. Never merge them.

- **Route tests (Supertest):** HTTP status codes, response body shape, auth enforcement, request parsing
- **Service unit tests (Vitest + mocks):** Business logic, error classification, computation, data transformation

**Default scope:** Route tests only. Service unit tests are added only if the developer requests them or if complex business logic (aggregation, multi-step workflows) warrants it.

---

## Auth Testing

For protected endpoints, one auth test is sufficient for the whole API (not per endpoint):

| # | Endpoint | Scenario | Expected |
|---|---|---|---|
| 1 | GET /api/categories | No auth token | 401 |

This verifies the auth middleware works. No need to repeat for every protected endpoint.

---

## Output Format

Always produce a single markdown table per resource group (Auth, Categories, Transactions, etc.). Keep scenario descriptions to one short phrase. Do not use Given/When/Then format unless explicitly requested.
