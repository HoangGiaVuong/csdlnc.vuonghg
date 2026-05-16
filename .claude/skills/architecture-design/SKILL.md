---
name: architecture-design
description: Architecture design methodology. Load when producing the architecture section of a design document — defining layers, boundaries, and separation of concerns for a full-stack application.
user-invocable: false
---

## Purpose

An architecture document defines the **layers** of the system and the **boundaries between them**. It does not describe implementation details. When this section is complete, every downstream design section and every writer agent must be able to work from it without ambiguity about what belongs where.

---

## Layered structure

A full-stack application has four layers. Define each one explicitly:

| Layer | Responsibility |
|---|---|
| Data access | Persistence: reads and writes to the data store. Owns the data model and all queries. |
| Service / business logic | Business rules: validates intent, enforces constraints, orchestrates data access. No knowledge of HTTP or UI. |
| API / transport | Translates between HTTP and service calls. No business logic. No direct data access. |
| Frontend | User interface: renders state, captures input, calls the API. No business logic. No direct data access. |

**Dependency direction is downward only.** Upper layers depend on lower layers; lower layers never depend on upper layers. State this rule explicitly in the architecture section.

---

## Boundaries

For each boundary between adjacent layers, the architecture document must state:

- **What crosses it** — the data shape (inputs and outputs) that flows between layers
- **What does not cross it** — types, errors, or concerns that must be transformed or absorbed before crossing
- **How the boundary is enforced** — interfaces or contracts, not implementations

Boundaries are the primary mechanism for preventing leakage. Define them precisely.

---

## Leakage patterns to prohibit

Call these out explicitly in the architecture as forbidden patterns — not as suggestions:

- **Business logic in the API layer** — controllers translate; they do not decide
- **Data-layer types exposed above the service layer** — the service layer transforms raw data into application types before returning them; raw persistence types stop at the data layer boundary
- **Direct data access from the API layer** — all data access goes through the service layer
- **Frontend components calling the data layer or services directly** — the frontend communicates exclusively through the API

---

## Separation of concerns

Each layer has **one reason to change**. State what that reason is for each layer in the architecture document:

- Data access changes when the data model changes
- Services change when business rules change
- API layer changes when the HTTP interface changes
- Frontend changes when the user interface or user experience changes

If a proposed change would require modifying two layers simultaneously for non-cross-cutting reasons, that is a design smell — the responsibility is in the wrong layer.

---

## What the architecture document must produce

1. A named list of layers with a single-sentence responsibility statement for each
2. An explicit description of each boundary: what crosses it, what does not, and how it is enforced
3. The dependency direction rule stated as a hard constraint
4. The list of prohibited leakage patterns
5. Any additional structural decisions specific to this application (e.g. monorepo layout, shared type contracts between backend and frontend) with explicit rationale

The architecture document is the foundation all subsequent sections build on. Every design decision in later sections must be traceable to a layer or boundary defined here.
