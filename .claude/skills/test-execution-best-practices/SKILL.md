---
name: test-execution-best-practices
description: Methodology for running test suites and reporting results — always capture complete untruncated output, return exit code, distinguish test failures from suite startup errors, and include full per-test failure detail.
user-invocable: false
---

## Always Capture Complete Output — Never Truncate

A truncated report hides failures. If a command produces long output, capture all of it before returning.

**Pass/fail/skip counts are never sufficient.** The Orchestrator and Diagnostic Subagent need the full per-test failure detail to classify and fix failures:
- Test name
- Expected vs actual values
- Stack trace (file path + line number)

Return exit code alongside output:
- Exit code `0` — all tests passed
- Exit code non-zero — test failures, or the suite failed to start

---

## Two Distinct Failure Types — Report Them Differently

| Failure type | What happened | How to identify |
|---|---|---|
| **Test failures** | Suite ran; specific tests failed | Exit code non-zero; output contains `✓`/`✗` lines and individual failure blocks |
| **Suite startup error** | Suite failed to run at all | No test results in output; error appears before any test lines |

**Suite startup errors** include:
- `Cannot find module` — missing import or wrong path
- TypeScript compilation error — type error in test or source file
- Missing config file — `vitest.config.ts` or `playwright.config.ts` not found
- Dependency not installed — `node_modules` absent or package missing
- Broken test setup — `globalSetup` or `beforeAll` threw before tests ran

These must be reported as **"suite failed to start"** — not as "N tests failed". The Diagnostic Subagent routes suite startup errors differently from test assertion failures.

---

## Required Report Format

Every execution result must include:

1. **Exit code** — the numeric exit code from the process
2. **Complete stdout + stderr** — untruncated; include everything
3. **Failure type classification:**
   - `"suite ran with N failures"` — tests ran, some failed
   - `"suite failed to start"` — suite did not run at all
4. **For suite startup errors:** the specific error message from stderr that caused the failure

Nothing else. Do not interpret results, propose fixes, or summarise beyond these four items.

---

## Scoping Execution

When the Orchestrator directs you to run a specific subset:

- **Specific file:** pass the file path as an argument (see `vitest` and `playwright` skills for exact syntax)
- **Specific test by name:** use the name pattern flag (see skill for the flag name per runner)
- **Full suite:** run without a path argument

Always run in single-pass mode — never in watch mode.
