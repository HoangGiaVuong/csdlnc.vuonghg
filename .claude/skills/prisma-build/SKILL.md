---
name: prisma-build
description: Prisma build sequence reference for build agents. Load when building the backend — mandatory 3-step ordering (generate → migrate → build), expected output patterns, and how to interpret Prisma CLI errors.
user-invocable: false
---

## Purpose

This skill covers the Prisma-specific build steps required on the backend before running `npm run build`. Apply this skill for every backend build. The ordering is mandatory — skipping or reordering steps causes downstream TypeScript compilation failures.

---

## Mandatory Backend Build Order

The backend requires three steps in this exact sequence:

```sh
# Step 1: Regenerate the Prisma Client
npx prisma generate

# Step 2: Apply pending migrations to the database
npx prisma migrate dev

# Step 3: Compile the backend TypeScript
npm run build
```

**Do not skip or reorder these steps.**

- `npm run build` imports the generated Prisma Client. If step 1 has not run after a schema change, the TypeScript compiler will fail with type errors that are not code bugs.
- `npm run build` assumes the database schema matches the migration history. Running it before step 2 is safe but wastes time if step 2 subsequently fails.
- If step 1 or step 2 exits non-zero, **stop** — do not run step 3.

---

## Step 1: `npx prisma generate`

Regenerates the Prisma Client TypeScript types from `prisma/schema.prisma`.

**Run after:** Any change to `schema.prisma`.
**Run before:** `npm run build`.

### Success output

```
✔ Generated Prisma Client (v5.x.x) to ./node_modules/@prisma/client in Xms
```

Exit code: `0`

### Failure: schema validation error

```
Error: Schema parsing
error: Type "Strng" is not supported.
  -->  schema.prisma:14
   |
14 |     name Strng
   |
```

Exit code: non-zero.
**Interpretation:** The schema file has a syntax or type error. Surface verbatim — this is a blocking error. Do not proceed to step 2.

### Failure: generator configuration error

```
Error: Generator "client" failed:
...
```

Exit code: non-zero. Surface verbatim.

---

## Step 2: `npx prisma migrate dev`

Applies any pending migrations to the development database.

**Requires:** `DATABASE_URL` environment variable set.

### Success output

```
The following migration(s) have been applied:

migrations/
  └─ 20240101120000_init/
    └─ migration.sql

✔ Generated Prisma Client (v5.x.x) to ./node_modules/@prisma/client in Xms
```

Exit code: `0`

### Success with no pending migrations

```
Already in sync, no schema changes or pending migrations.
```

Exit code: `0`. This is a normal outcome — not a warning, not an error.

### Warning: drift detected

```
⚠️  Drift detected: Your database schema is not in sync with your migration history.

The following is a summary of the differences between the expected database schema given your migrations files, and the actual schema of the database.
...
```

Exit code: may still be `0` depending on severity.
**Interpretation:** The database state differs from what the migration history expects. This is a warning, not necessarily a blocking failure. Surface the full output to the Orchestrator and include the exit code — let the Orchestrator decide.

### Failure: database connection error

```
Error: P1001: Can't reach database server at `localhost:5432`
Please make sure your database server is running at `localhost:5432`.
```

Exit code: non-zero.
**Interpretation:** The database is unreachable. This is an environment/infrastructure issue, not a code error. Surface verbatim and stop.

### Failure: missing environment variable

```
error: Environment variable not found: DATABASE_URL.
  -->  schema.prisma:9
   |
 9 |     url = env("DATABASE_URL")
   |
```

Exit code: non-zero.
**Interpretation:** `DATABASE_URL` is not set in the environment. This is an environment setup error, not a code error. Surface verbatim and stop.

---

## Step 3: `npm run build`

Compiles the backend TypeScript. Only run after steps 1 and 2 succeed.

See the `npm` skill for how to read `package.json` scripts and interpret npm errors.

---

## Error Interpretation Quick Reference

| Output contains | Step | Type | Action |
|---|---|---|---|
| `Type "X" is not supported` | generate | Schema error | Stop; surface verbatim |
| `Schema validation errors` | generate | Schema error | Stop; surface verbatim |
| `✔ Generated Prisma Client` | generate | Success | Continue to step 2 |
| `Already in sync` | migrate | Success (no-op) | Continue to step 3 |
| `migration(s) have been applied` | migrate | Success | Continue to step 3 |
| `Drift detected` | migrate | Warning | Surface; include exit code; let Orchestrator decide |
| `Can't reach database server` | migrate | Env error | Stop; surface verbatim |
| `Environment variable not found` | migrate | Env error | Stop; surface verbatim |
