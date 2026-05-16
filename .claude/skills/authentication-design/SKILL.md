---
name: authentication-design
description: Authentication design methodology. Load when producing the authentication design section — token strategy, token lifecycle, user-scoped data access, and protected/public route classification.
user-invocable: false
---

## Purpose

Authentication design is a **first-class design artefact** — it must be completed before the data model and API contracts, because it constrains both. The authentication design section produces a set of hard constraints that every subsequent design section and writer agent must respect.

---

## What this section must specify

### 1. Token strategy

State explicitly:
- What credential is issued on successful login (token type, format)
- Where it is stored on the client (e.g. memory, cookie, local storage) — and why; storage choice has security implications
- How it is transmitted on subsequent requests (e.g. Authorization header, cookie)
- What the server validates on each request (signature, expiry, claims)

No aspect of this should be left implicit. If another design section references "the auth token", it must be unambiguous what that means.

### 2. Token lifecycle

State explicitly:
- Token expiry duration — what happens when a token expires
- Refresh strategy — if tokens are refreshed, specify how (refresh token, re-login, sliding expiry); if not, state that explicitly
- Logout behaviour — is the token invalidated server-side, or is it simply discarded client-side? If server-side invalidation is required, the data model must include a mechanism to support it

### 3. Data access constraint

State this rule once, prominently, as a **hard constraint**:

> Every data query is scoped to the authenticated user. No service method returns data belonging to a different user. This constraint is not optional and is not enforced by convention — it is enforced by design, at the service layer, in every query.

This constraint propagates into:
- Every service method signature (it must receive the authenticated user's identity)
- Every database query (it must include a user ownership filter)
- The data model (every user-owned entity must have an explicit owner reference)

### 4. Protected vs public route classification

Produce an exhaustive, explicit list of every route in the application classified as:
- **Public** — accessible without authentication
- **Protected** — requires a valid, non-expired token; unauthenticated requests are rejected

There must be no unclassified routes. Implicit assumptions ("of course the dashboard is protected") are not acceptable here — state it.

### 5. Auth middleware contract

State what the auth middleware does and what it attaches to the request context for downstream handlers:
- What it validates (token presence, signature, expiry)
- What it rejects (and with what error response)
- What it attaches to the request context on success (decoded user identity fields — be specific)
- What downstream handlers are permitted to trust from the request context (and what they must not assume)

---

## Outputs and downstream constraints

The authentication design section must conclude with an explicit list of constraints it places on subsequent sections:

| Constraint | Applies to |
|---|---|
| Every user-owned entity needs an owner reference field | Data model design |
| Every protected endpoint must validate the auth token before processing | API contract design |
| Every service method operating on user data must accept and enforce user identity | Backend writer |
| The frontend must handle token storage, injection, and expiry transparently | UI design, Frontend writer |
| Protected vs public classification must be reflected in routing | UI design |

These constraints are binding. Downstream sections do not re-derive them — they reference this section.
