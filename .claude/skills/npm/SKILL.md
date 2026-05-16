---
name: npm
description: npm CLI reference for build agents. Load when running npm commands — install vs ci, script execution, reading package.json scripts, and interpreting npm error output.
user-invocable: false
---

## Purpose

This skill covers npm CLI usage for build execution. Apply these patterns when installing dependencies, running build or test scripts, and interpreting npm errors.

---

## Dependency Installation

### `npm install`

Installs all dependencies from `package.json`. Updates `package-lock.json` if it resolves new versions.

```sh
npm install
```

**When to use:** Before the first build of a given side (backend or frontend) in a session, and whenever a new dependency may have been added.

### `npm ci`

Installs exactly the versions in `package-lock.json`. Fails if `package-lock.json` is absent or out of sync with `package.json`.

```sh
npm ci
```

**When to use:** Reproducible builds where lockfile accuracy is required. Faster than `npm install` when the lockfile is current. Fails loudly on lockfile mismatch — do not use if `package-lock.json` might not exist.

| | `npm install` | `npm ci` |
|---|---|---|
| Lockfile required | No | Yes |
| Updates lockfile | Possibly | Never |
| Speed | Slower | Faster |
| Reproducibility | Lower | Higher |

---

## Running Scripts

### `npm run <script>`

Executes the named script from the `"scripts"` field of `package.json`.

```sh
npm run build
npm run dev
npm run lint
```

**Always read `package.json` before interpreting errors.** `npm run build` might invoke `tsc`, `vite build`, `esbuild`, or a custom chain — the actual tool and its flags determine what the output means.

```json
// package.json example
{
  "scripts": {
    "build": "tsc --project tsconfig.build.json",
    "dev": "ts-node-dev src/index.ts",
    "lint": "eslint src"
  }
}
```

Reading this: `npm run build` runs `tsc --project tsconfig.build.json`, so TypeScript compiler errors in the output originate from `tsc`, not from npm itself.

---

## npm Error Output Interpretation

### `MODULE_NOT_FOUND` / `Cannot find module`

```
Error: Cannot find module 'express'
Require stack:
- /app/src/index.ts
```

**Cause:** A required package is not installed.
**Action:** Run `npm install` and rebuild.

---

### `missing script: <name>`

```
npm error missing script: buld
```

**Cause:** The script name is not in `package.json`'s `"scripts"` field — either a typo in the command or the script was not added.
**Action:** Read `package.json` to verify available script names.

---

### `ERESOLVE` / peer dependency conflict

```
npm error code ERESOLVE
npm error ERESOLVE unable to resolve dependency tree
npm error
npm error While resolving: myapp@1.0.0
npm error Found: react@18.2.0
npm error node_modules/react
npm error   react@"^18.2.0" from the root project
npm error
npm error Could not resolve dependency:
npm error   peer react@"^17.0.0" from some-package@2.0.0
```

**Cause:** A package requires a peer dependency version that conflicts with the installed version.
**Action:** Surface the full npm output verbatim to the Orchestrator — do not attempt to resolve peer conflicts autonomously.

---

### `ENOENT` — file or path not found

```
npm error code ENOENT
npm error syscall open
npm error path /app/package.json
npm error errno -2
```

**Cause:** npm cannot find `package.json` (wrong working directory) or a referenced file is missing.
**Action:** Surface verbatim. This is typically an environment or path issue.

---

## Common Patterns

```sh
# Full install + build sequence (backend example)
cd /app/backend
npm install          # or npm ci
npm run build        # reads package.json to determine actual command

# Read scripts before running
cat package.json     # inspect "scripts" field
npm run build        # then run
```
