---
name: requirements-scope
description: Requirements & Scope design methodology. Load when producing the requirements and scope section of a design document — extracting features, defining project boundaries, and specifying the tech stack.
user-invocable: false
---

## Purpose

The Requirements & Scope section is the **first section** of the high-level design document. It translates the developer's raw specification into a structured, unambiguous foundation that every downstream design section builds on. When this section is complete, the full feature set is closed, the project boundaries are explicit, and the technology choices are locked.

---

## Subsections

The Requirements & Scope section must contain exactly these six subsections, in order:

### 1. Project Description

A clear, concise summary of what is being built — written in the design-agent's own words, not copied from the developer's prompt. It must answer:

- **What** is the application?
- **Who** uses it? (single-user, multi-user, roles)
- **How** do they interact with it? (web app, CLI, API-only, etc.)
- **What is the core value proposition?** (one sentence)

Keep it to one paragraph. Do not include implementation details or technology names — those belong in Tech Stack.

### 2. Features

A **numbered list** of all features the application must include. Each feature is:

- **One line** — a short imperative description (e.g., "Record a new income or expense transaction")
- **Derived from the developer's prompt** — not invented. If the prompt says "minimal" or "simple", scope to the smallest useful feature set.
- **Atomic** — each feature is independently testable and implementable. Do not bundle multiple capabilities into one feature.
- **Closed** — this list is the complete feature set. Downstream sections may not add features.

Ordering convention: authentication features first, then core CRUD features, then read/summary features.

### 3. User Stories

For each feature in the Features list, write one or more **user stories** that describe how a user interacts with that feature. User stories make features concrete and testable by grounding them in user intent and expected behaviour.

Format each story as:

> **As a** [role], **I want to** [action] **so that** [benefit/outcome].

Rules:

- **One story per distinct interaction path.** A feature with multiple user-facing behaviours (e.g., "Transaction History" might have filtering, sorting, and pagination) should have a separate story for each.
- **Grouped by feature.** Use the feature number and name as a subheading (e.g., `#### Feature 1 — User Registration`), then list the stories beneath it.
- **Derived from features, not invented.** Every story must trace back to a numbered feature. Do not introduce new capabilities.
- **Include acceptance context.** Each story should be specific enough that a tester can determine pass/fail from the story alone — include the key conditions or expected outcomes where helpful.
- **Keep the role consistent.** For a single-user app, the role is typically "registered user" or "unauthenticated user". Do not invent roles not supported by the features.

### 4. In-Scope

A bulleted list of what this project **will** deliver. Be specific and concrete. Each bullet should be verifiable — someone reading it can determine whether the deliverable was achieved or not. Include:

- Functional capabilities (derived from the feature list, but may add cross-cutting qualities like "input validation on client and server")
- Structural deliverables (monorepo layout, project structure)
- Quality attributes (responsive design, error handling patterns)
- Technology constraints (use only the prescribed stack)

### 5. Out-of-Scope

A bulleted list of what this project will **explicitly NOT** deliver. This section prevents scope creep and eliminates ambiguity. Include:

- **Adjacent features** that a reasonable person might assume are included but are not (e.g., recurring transactions for a finance app, password reset for an auth system)
- **Capabilities excluded by "simple" or "minimal" language** in the developer's prompt
- **Platform and infrastructure concerns** not mentioned (mobile app, deployment, CI/CD)
- **Enhancement-tier features** (data export, charts, dark mode, notifications, etc.)

Be comprehensive — it is better to over-specify exclusions than to leave room for assumption.

### 6. Tech Stack

A table listing every technology organized by layer. Rules:

- **Use the developer's prescribed stack exactly** — no additions, no substitutions, no upgrades
- If the developer did not specify a technology for a required concern, choose one and state the rationale
- Format as a two-column table: Layer | Technology
- Group by: backend, frontend, testing, tooling

---

## Constraints placed on downstream sections

The Requirements & Scope section produces binding constraints for every subsequent design section:

- **Feature list is closed.** No downstream section may introduce a feature not in this list.
- **User stories define acceptance.** Downstream sections (especially API contracts, UI design, and test plans) must trace back to the user stories as the source of expected behaviour.
- **Out-of-scope items are prohibited.** No downstream section may design for an out-of-scope item.
- **Tech stack is locked.** No downstream section may introduce a technology not listed here.
- **In-scope qualities are mandatory.** Every in-scope bullet must be addressed by at least one downstream section.

State these constraints explicitly at the end of the section or in the summary returned to the Orchestrator.

---

## What the section must produce

1. A one-paragraph project description answering what, who, how, and why
2. A closed, numbered feature list — atomic, ordered, derived from the prompt
3. User stories grouped by feature — one or more per feature, covering each distinct interaction path
4. A verifiable in-scope list covering functional, structural, and quality deliverables
5. A comprehensive out-of-scope list eliminating adjacent-feature ambiguity
6. A tech stack table matching the developer's specification exactly

The Requirements & Scope section is the foundation all subsequent sections build on. Every design decision in later sections must be traceable to a feature, scope item, user story, or tech choice defined here.
