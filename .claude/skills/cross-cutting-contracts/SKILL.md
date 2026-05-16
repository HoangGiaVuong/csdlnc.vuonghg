---
name: cross-cutting-contracts
description: Cross-cutting contract design methodology. Load when producing the cross-cutting contracts section — pagination, filtering/sorting conventions, error code taxonomy, and response envelope structure applied uniformly across the entire API and UI.
user-invocable: false
---

## Purpose

Cross-cutting decisions are conventions that apply uniformly across the entire API and UI. They must be made **once**, documented here as binding rules, and referenced — not re-derived — by every subsequent design section and writer agent.

If these decisions are not made here, writer agents will make them independently. Independent choices produce inconsistent APIs (different pagination shapes on different endpoints, different error formats from different routes) that are expensive to fix after implementation.

---

## What this section must specify

### 1. Pagination

Choose one strategy and define it completely:

**Offset + limit (simpler, suitable for most cases):**
- Request parameter names (e.g. `page`, `limit` or `offset`, `limit`)
- Default values for each parameter
- Maximum allowed `limit` value (prevent runaway queries)
- Response envelope shape: total count, current page/offset, items array

**Cursor-based (for large or real-time datasets):**
- Cursor parameter name and format
- Response envelope shape: next cursor, previous cursor (if supported), items array

Whichever strategy is chosen, it must be applied to **every list endpoint** in the API without exception. State this as a rule.

### 2. Filtering and sorting

Define the parameter naming convention applied uniformly across all list endpoints:
- Sort field parameter name and accepted values
- Sort direction parameter name and accepted values (e.g. `asc`, `desc`)
- Filter parameter convention — how field-level filters are expressed in the query string
- Which fields are filterable vs sortable is per-endpoint; the convention for expressing filters and sorts is global

### 3. Error code taxonomy

Define a finite, named set of machine-readable error codes that cover all expected error conditions across the application. Every error response uses a code from this set.

Required categories to cover:
- Validation failure (malformed or invalid request data)
- Authentication failure (missing or invalid token)
- Authorisation failure (valid token, but insufficient permission)
- Not found (requested resource does not exist)
- Conflict (state conflict — e.g. duplicate unique value)
- Server error (unexpected internal failure)

For each code, state:
- The code string (e.g. `VALIDATION_ERROR`)
- The HTTP status code it maps to
- A one-line description of when it is used

The taxonomy is closed — codes are not invented per-endpoint. If an error condition does not fit an existing code, the taxonomy must be explicitly extended here.

### 4. Response envelope structure

Define a single wrapper structure applied to all API responses — success and error alike:

Success response shape (example — adapt to the application):
```
{
  data: <resource or resource array>,
  meta: <pagination info or other response metadata, if applicable>
}
```

Error response shape (example — adapt to the application):
```
{
  error: {
    code: <string from the taxonomy>,
    message: <human-readable description>,
    details: <field-level detail for validation errors, optional>
  }
}
```

Rules:
- **Never mix bare responses with enveloped ones** — all responses use the envelope
- The shape is fixed — writer agents do not invent alternative response structures

---

## Rationale requirement

For each of the four decisions above, state a brief rationale. Writer agents need to understand the intent — not just the rule — so they can apply it correctly in edge cases without asking.

---

## Downstream constraint

Every API endpoint contract, every service return type, and every frontend API call handler must conform to the conventions defined here. These are not defaults — they are binding. Reference this section in any downstream section that touches list endpoints, error handling, or response shapes.
