---
name: test-planning-best-practices
description: Core test planning methodology. Load for every test plan section — concise scenario tables, layer assignment, and coverage rules focused on core feature verification.
user-invocable: false
---

## Purpose

This skill defines how to write a test plan. The default output is **concise** — a scannable table of scenarios, not verbose prose. Apply it on every invocation of the test planner.

---

## Default Output Format

**Use a table.** Each test scenario is one row. No multi-line Given/When/Then blocks unless the developer explicitly requests verbose format.

```markdown
| # | Target | Scenario | Expected |
|---|---|---|---|
| 1 | POST /api/items | Valid body | 201, returns created item |
| 2 | POST /api/items | Missing required field | 400 VALIDATION_ERROR |
| 3 | LoginPage | Renders form | Email and password inputs visible |
```

Each row must be traceable to a requirement or design decision. If it cannot be traced, it does not belong in the plan.

---

## Coverage Scope — Core Features First

**Default scope is basic verification of core features:** happy path + key error cases only. Do not exhaustively enumerate every edge case, every error code per endpoint, or every validation field unless the developer asks for comprehensive coverage.

A good default plan for an endpoint covers:
- Happy path (valid request → success response)
- 1–2 key error cases (the most important failure modes)
- Auth check (if protected — one test for no token → 401)

A good default plan for a frontend page covers:
- Renders correctly with data
- Key interaction works (form submit, button click)
- Error/empty state (if applicable)

---

## Layer Assignment

Assign each scenario to exactly one layer. Do not duplicate across layers.

| Layer | Tool | Use for |
|---|---|---|
| **Route** | Supertest | HTTP status codes, response shape, auth enforcement |
| **Component** | RTL + Vitest | User-visible rendering, form interaction, state display |
| **E2E** | Playwright | Cross-layer flows where integration itself is the risk |

Each scenario lives at the cheapest layer where it can be tested reliably.

---

## Plan Structure

A test plan has up to 4 sections. Each is a concise table:

1. **Backend route tests** — table of endpoint scenarios
2. **Frontend component tests** — table of page/component scenarios
3. **E2E tests** (if requested) — table of user flow scenarios
4. **Test infrastructure** — brief list of config files and shared helpers needed

Keep the total plan short enough to review in under 2 minutes.
