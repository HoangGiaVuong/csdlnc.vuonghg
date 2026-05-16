---
name: implementation-sequencing
description: Implementation sequencing methodology. Load when producing the implementation sequencing section — ordering stages by dependency, identifying parallelism, and defining unambiguous inputs, outputs, and scope for each stage.
user-invocable: false
---

## Purpose

The implementation sequencing section resolves the **dependency graph** of all implementation work and produces an ordered stage plan. Each stage maps to one writer agent invocation. The Orchestrator uses this plan to schedule and parallelise writer invocations — so ambiguity here directly causes scheduling errors and wasted work.

---

## Dependency-first thinking

A stage may only begin when all of its inputs are fully available. Before ordering stages, identify every dependency:

- Which stages produce artefacts that other stages require?
- Which stages require a running database or migrated schema?
- Which stages require a running backend before they can proceed?

Build a mental dependency graph. The sequence that emerges from that graph is the correct order — not the order that feels natural or conventional.

---

## Identifying independent stages

Stages that share no dependencies can be noted as independent. The Orchestrator executes all stages sequentially — identifying independence is useful for noting where the ordering constraint is flexible, but it does not imply parallel execution.

Common independent pairs in a full-stack build:
- Frontend structure and component scaffolding can begin once API contracts are finalised, even while the backend is still being implemented (contracts serve as the interface)
- Test writing for a completed layer can begin before the next layer is started

State independence explicitly: "Stage A and Stage B share no dependencies — either order is valid."

---

## Stage specification

For each stage, the design must specify all three elements:

### Inputs
List the concrete artefacts this stage requires to begin — by name, not by implication:
- Specific design document sections
- Specific files or directories produced by prior stages
- External prerequisites (running database, migrated schema, etc.)

"Depends on the backend" is not a valid input specification. "Requires `/backend/src/services/` to be complete and building successfully" is.

### Outputs
List the concrete artefacts this stage produces — by path or name:
- Files created or modified
- Schemas generated or migrated
- Services started or reachable

### Scope
State explicitly:
- What this stage includes — what the writer will produce
- What this stage excludes — what the writer must not touch, even if it seems related

Scope boundaries are how the Orchestrator avoids context-piece overlap between parallel invocations. If scope is ambiguous, two writer invocations may produce conflicting artefacts.

---

## Stage granularity

Each stage maps to one writer agent invocation. Size stages appropriately:

- Too large: a stage that encompasses an entire layer (all backend, all frontend) gives one invocation too much context and produces too much output to review
- Too small: a stage per file produces excessive overhead
- Correct: a stage per architectural layer or concern (data model, service layer, API layer, frontend structure, frontend integration)

Use the layer breakdown from the architecture section as the starting point for stage granularity.

---

## Constraint documentation

If the implementation order creates a constraint that is not obvious from the design alone, flag it explicitly:

Examples:
- "The frontend API integration stage requires the backend API layer to be running and serving real responses — a mock server is not sufficient because the integration tests validate against the actual contract"
- "Database migrations must be applied before the backend build step — the build generates typed clients from the live schema"

These are constraints the Orchestrator must enforce. If they are not in the sequencing section, the Orchestrator will not know to enforce them.

---

## Output format

Present the implementation sequence as:
1. A numbered stage list — name, inputs, outputs, and scope for each stage (use a table)
2. An independence note listing any stages with no shared dependencies where order is flexible
3. A constraint list for any non-obvious ordering requirements

The sequencing section is the Orchestrator's execution plan. It must be complete enough to schedule every writer invocation without re-deriving dependencies.
