---
name: debugging
description: Debugging skill for the diagnostic agent. Load when diagnosing a build or test failure — structured attempt log format, three-way failure classification (implementation vs test vs environment), classification signals, and escalation rules.
user-invocable: false
---

## Purpose

This skill covers how to diagnose failures, classify them, and record the diagnosis in the attempt log. Apply it on every invocation of the diagnostic agent.

---

## Attempt Log

### Location

The attempt log path is provided in the invocation context. Use that path exactly.

### Creating the log

If the log does not exist, create it with this header before writing the first entry:

```markdown
# Attempt Log

_Records every diagnosis for this failure context. Append only — do not modify prior entries._

---
```

### Format

The log is append-only markdown. Each entry is separated by `---`. Never modify or delete a prior entry.

---

## Structured Diagnosis Entry

Each entry must contain exactly these fields, in this order:

```markdown
## Attempt <N>

**Timestamp:** <ISO 8601, e.g. 2026-03-25T14:02:11Z>
**What was attempted:** <one sentence — which build or test step ran>
**Failure summary:** <one to three sentences — what went wrong and where>
**Classification:** <Implementation error | Test error | Environment/configuration error>
**Root cause hypothesis:** <concise statement of the most likely cause>
**Proposed fix:** <specific and actionable — include file path and line number if applicable>
```

`N` is the attempt number. Increment from the last entry in the log. If the log is new, `N = 1`.

---

## Three Failure Classifications

| Classification | When to use | Fix target |
|---|---|---|
| **Implementation error** | Source code logic is wrong — type error, missing import, incorrect business logic, wrong API call shape, missing return | Implementation files — writer agent applies the fix |
| **Test error** | The test itself is wrong, tests an implementation detail rather than behaviour, or asserts a value not specified by the spec | Human checkpoint required before any modification — do NOT propose a test change |
| **Environment/configuration error** | Missing env var, unreachable database, missing dependency, wrong working directory, tooling misconfiguration | Environment or configuration — not a source code bug |

### Signals for each classification

**Implementation error:**
- TypeScript compiler error referencing a source file (`.ts` in `src/`, not in `__tests__/`)
- Runtime stack trace pointing to application code
- Assertion failure where the expected value matches the spec but the actual value does not
- `Property does not exist`, `Type is not assignable`, `Cannot read properties of undefined` in source files

**Test error:**
- Test asserts an implementation detail (internal state, private method output) not visible to users
- Test expects a value that does not appear in the design doc or spec
- Test is brittle — fails due to ordering, timing, or environment rather than correctness
- Assertion message describes behaviour the spec does not require
- Test imports mocked modules but the mock does not reflect actual API contract

**Environment/configuration error:**
- `ENOENT`, `MODULE_NOT_FOUND`, `Cannot find module` before any application code runs
- `Environment variable not found: DATABASE_URL`
- `Can't reach database server`, `ECONNREFUSED`
- `command not found`, `npx: not found`
- `Port already in use`
- Error appears in the build tool or test runner output before any test or source file is loaded

---

## Reading Failure Output

1. Read the **complete** failure output — do not skim.
2. Identify the **first** error, not the last. Cascading errors are symptoms; the first error is the cause.
3. Read the source file at the file path and line number referenced in the first error before forming the hypothesis.
4. If the error does not reference a specific file, read the entry point and trace the call path manually.

---

## Escalation Rules

**Test error → human checkpoint, not a proposed fix.**
Never propose modifying a test file. Classify as `Test error`, state what is wrong with the test in the hypothesis, and leave `Proposed fix` as: `Human checkpoint required — test correctness must be verified against the spec before modification.`

**Ambiguous root cause → state both candidates.**
If two root causes are equally plausible, do not guess. Write:
```
Root cause hypothesis: Ambiguous — two candidates:
1. <first candidate with evidence>
2. <second candidate with evidence>
```

**Attempt count and retry decision → Orchestrator only.**
Never increment the attempt count yourself beyond recording `N`. Never decide whether to retry or escalate — the Orchestrator reads the log entry count and applies the retry limit.

---

## Example Entry

```markdown
## Attempt 2

**Timestamp:** 2026-03-25T14:02:11Z
**What was attempted:** Backend build — `npx prisma generate && npm run build`
**Failure summary:** TypeScript compilation failed with one error. `src/services/transaction.service.ts:47` references `tx.userId` but the Prisma `Transaction` model does not have a `userId` field; the field is named `ownerId` in `schema.prisma`.
**Classification:** Implementation error
**Root cause hypothesis:** Field name mismatch — the service was written with `userId` but the schema defines `ownerId`. The service was not updated after the schema field was renamed.
**Proposed fix:** In `src/services/transaction.service.ts` line 47, replace `tx.userId` with `tx.ownerId`. Verify all other references to `userId` on the `Transaction` type in the same file.
```
