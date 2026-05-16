---
name: frontend-test-planning
description: Frontend test plan methodology. Load when planning frontend tests — concise page/component coverage table, user-visible behaviour focus, deduplication against backend tests, and default scope for core feature verification.
user-invocable: false
---

## Purpose

This skill covers how to plan frontend test coverage. The default output is a **concise table** — not verbose scenario blocks. Apply it when writing the frontend section of the test plan.

---

## Default Coverage Per Page

For each page, plan **renders correctly + key interaction + error/empty state** by default. Do not enumerate every possible state or interaction unless the developer asks for comprehensive coverage.

**Default (concise):**

| # | Page/Component | Scenario | Verification |
|---|---|---|---|
| 1 | LoginPage | Renders form | Email and password inputs visible, submit button present |
| 2 | LoginPage | Successful login | Calls login(), navigates away |
| 3 | LoginPage | API error | Shows error message |

---

## Target: User-Visible Behaviour Only

Frontend tests verify what the user can see and do. Never plan tests for:
- Internal React state variables
- Props passed between components
- Whether a specific hook was called
- CSS class names or style values

Valid targets: rendered text, visible/hidden elements, error messages, navigation after interaction.

---

## Deduplication Rule

Do not re-plan scenarios already covered by backend route tests.

| Backend already covers | Frontend should cover instead |
|---|---|
| API returns 400 when email missing | Form shows "Email is required" message |
| API returns 401 on bad token | App redirects to login page |
| API returns 200 with resource | Success feedback shown, form cleared |

---

## Shared Components

For simple presentational components (spinners, error messages, empty states), plan at most 1 test each — "renders correctly with props". Skip if the component is trivially simple (just a div with text).

---

## Output Format

Always produce a single markdown table per page/component group. Keep scenario descriptions to one short phrase. Do not use Given/When/Then format unless explicitly requested.
