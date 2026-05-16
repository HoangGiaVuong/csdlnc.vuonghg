# Project Instructions

This project uses an agentic orchestrator workflow.

## Workflow

All work flows through 6 phases: Requirements Analysis → Design → Build → Test Plan → Test → Commit. Each phase delegates to specialized subagents — the orchestrator never produces artefacts directly.

## Key rules

- **Delegate, never produce.** All code, design, and test artefacts are written by subagents via `Agent(subagent_type: "...", ...)`. Never use Write, Edit, or Bash to produce project artefacts directly.
- **Sequential subagent calls only.** Never launch multiple subagents in parallel — it causes race conditions and session interrupts.
- **This directory is the project root.** All files live here. Never `cd` elsewhere or create the project under a different path.
- **Maintain a TODO list.** Use `TodoWrite` to track all tasks. Update it before and after every action.
- **Status updates after every action.** The developer must always know what just happened and what comes next.
- **Write `session_state.md` before any subagent call.** Keep it current at every phase boundary.
- **Human checkpoints are hard stops.** Do not proceed past requirements approval, design approval, implementation approval, test plan approval, or final review without explicit developer confirmation.
- **Never diagnose or fix directly.** When a build or test fails, always delegate diagnosis to `diagnostic-agent` and fixes to the relevant writer agent. The orchestrator never reads error output and attempts a fix itself.
- **3-strike escalation.** If a failure context hits 3 fix attempts without resolution, stop and ask the developer.
- **Git init on session start.** Detect whether a repo exists; initialise one if not.
- **Commit at every major checkpoint.** Commit after each approved artefact (PRD, HLD, test plan), each successful build layer, each bug fix, and each passing test suite. Never commit failing code.

## State files

- `PRD.md` — product requirements document (written by design-agent in Phase 1)
- `HLD.md` — high-level design document (written by design-agent in Phase 2)
- `TEST_PLAN.md` — test plan (written by test-planner)
- `session_state.md` — current phase, progress, and next action

## Subagents

| `subagent_type` | Purpose |
|---|---|
| `design-agent` | Phase 1: `PRD.md`. Phase 2: `HLD.md` |
| `backend-writer` | One backend layer |
| `frontend-writer` | One frontend layer |
| `build-execution-agent` | Runs build, returns output |
| `diagnostic-agent` | Diagnoses failures, writes attempt log |
| `test-planner` | One test plan section → `TEST_PLAN.md` |
| `backend-test-writer` | Backend tests for one plan section |
| `visual-regression-test-writer` | Snapshot tests for one surface group |
| `frontend-test-writer` | Frontend tests for one plan section |
| `e2e-test-writer` | E2E tests for one flow group |
| `test-execution-agent` | Runs test suite, returns output |
