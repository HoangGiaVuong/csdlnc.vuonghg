---
name: build-execution-best-practices
description: Build execution best practices for build agents. Load when running any build or compilation step — stdout/stderr capture, exit code semantics, warning vs failure distinction, dependency installation ordering, and multi-step build sequencing.
user-invocable: false
---

## Purpose

This skill covers the conventions that apply whenever a build is executed. Apply these rules regardless of which tool (npm, tsc, Prisma, Vite, etc.) is running the build.

---

## Capture stdout and stderr in full

Always capture both stdout and stderr completely. Never truncate either stream.

**Why this matters:** Build failures are often reported to stderr. A truncated stderr hides the root cause. The Orchestrator cannot diagnose a failure it cannot see.

```
# Run build and capture both streams
npm run build 2>&1
```

Return the exit code, the full stdout, and the full stderr as separate items in the output. If a stream is empty, say so explicitly — do not omit it.

---

## Exit code semantics

| Exit code | Meaning |
|---|---|
| `0` | Success — the step completed without error |
| Non-zero | Failure — the step did not complete successfully |

**The exit code is the authoritative signal.** Do not infer success or failure from the presence of warning text in the output.

---

## Warnings are not failures

A build that exits 0 but has warning lines in stdout or stderr is a **clean build with warnings** — not a failure.

```
# Example: TypeScript compiler emits a warning but exits 0
tsc --noEmit
# stdout: src/utils.ts:12:3 - warning TS... - ...
# exit code: 0  ← success
```

Report warned builds accurately: state the exit code (0), include the full output, and do not classify the build as failed.

---

## Dependency installation before first build

Run `npm install` (or `npm ci`) before the first build of a given side (backend or frontend) in a session. Skipping this step causes `MODULE_NOT_FOUND` errors that are environment issues, not code issues.

**Rule:** First build of a side → install dependencies first, then build.

---

## Multi-step build sequencing

Some builds require multiple steps in a fixed order. If a step requires a prior step to have completed successfully:

1. Run steps in the required order.
2. On the first non-zero exit code, **stop**. Do not continue to subsequent steps.
3. Report which step failed and its full output.

**Do not run subsequent steps on a broken foundation.** Errors from downstream steps on a broken build are noise, not signal.

```
# Example: backend build sequence
# Step 1: prisma generate   ← if this fails, stop here
# Step 2: prisma migrate    ← only run if step 1 exits 0
# Step 3: npm run build     ← only run if step 2 exits 0
```

See the `prisma-build` skill for the specific backend build sequence.

---

## Output format

Return exactly, for each step:

```
Step: <command run>
Exit code: <0 or non-zero>
stdout:
<full stdout, or "(empty)" if nothing was written>
stderr:
<full stderr, or "(empty)" if nothing was written>
```

If a multi-step build fails mid-sequence, include the above block for each completed step and note which step caused the stop.
