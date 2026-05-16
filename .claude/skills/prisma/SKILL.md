---
name: prisma
description: Prisma ORM reference for backend implementation. Load when writing the data model layer — schema syntax, migration workflow, CRUD client API, relation loading, transactions, and client singleton setup.
user-invocable: false
---

## Purpose

This skill covers the Prisma schema language and the Prisma Client API used in the data model and service layers. Apply these patterns when writing `schema.prisma`, migration commands, seed scripts, and any service method that calls the database.

---

## Schema Structure

A Prisma schema has three top-level blocks:

```prisma
datasource db {
  provider = "sqlite"       // or "postgresql"
  url      = env("DATABASE_URL")
}

generator client {
  provider = "prisma-client-js"
}

model User {
  // fields and relations
}
```

The `url` is always loaded from an environment variable — never hardcoded.

---

## Field Types

| Prisma type | Mapped to |
|---|---|
| `String` | TEXT / VARCHAR |
| `Int` | INTEGER |
| `Decimal` | DECIMAL / NUMERIC |
| `DateTime` | TIMESTAMP |
| `Boolean` | BOOLEAN |

Append `?` for nullable (optional) fields. Omit `?` for required fields:

```prisma
name      String     // required
bio       String?    // nullable
```

---

## Field Attributes

| Attribute | Purpose |
|---|---|
| `@id` | Designates the primary key |
| `@default(cuid())` | Auto-generates a CUID on insert — preferred for string IDs |
| `@default(now())` | Sets the current timestamp on insert |
| `@default(autoincrement())` | Auto-incrementing integer ID |
| `@unique` | Enforces a uniqueness constraint |
| `@updatedAt` | Auto-updates to the current timestamp on every write |
| `@@index([field1, field2])` | Creates a composite database index |

---

## Enums

```prisma
enum TransactionType {
  INCOME
  EXPENSE
}

model Transaction {
  type TransactionType
}
```

---

## Relations

Relations require a declaration on **both** sides of the relationship:

```prisma
model User {
  id           String        @id @default(cuid())
  transactions Transaction[]  // one-to-many: back-reference
}

model Transaction {
  id        String   @id @default(cuid())
  userId    String
  user      User     @relation(fields: [userId], references: [id], onDelete: Cascade)
}
```

- The side that holds the foreign key declares `@relation(fields: [...], references: [...])`
- `onDelete` must always be specified explicitly — never rely on the database default

---

## Migration Workflow

**Adding or changing the schema:**

```bash
npx prisma migrate dev --name <descriptive-name>
```

This creates a new migration file, applies it to the database, and regenerates the Prisma Client. Always use `migrate dev` — never `db push` — in this project. `db push` does not create tracked migration files.

**After schema changes without a migration (e.g. pulling from another branch):**

```bash
npx prisma generate
```

Regenerates the client from the current schema without creating a migration.

**Seed script:**

Defined in `package.json`:

```json
{
  "prisma": {
    "seed": "ts-node prisma/seed.ts"
  }
}
```

Invoked with:

```bash
npx prisma db seed
```

---

## Client Singleton

Instantiate `PrismaClient` once at the module level and export the instance. Never instantiate it inside a function or per-request:

```ts
// src/db/prisma.ts
import { PrismaClient } from '@prisma/client';

const globalForPrisma = global as unknown as { prisma: PrismaClient };

export const prisma =
  globalForPrisma.prisma ?? new PrismaClient();

if (process.env.NODE_ENV !== 'production') {
  globalForPrisma.prisma = prisma;
}
```

Import `prisma` from this module everywhere the database is accessed.

---

## CRUD Methods

```ts
// Find all (with optional filter and pagination)
const users = await prisma.user.findMany({
  where: { deletedAt: null },
  orderBy: { createdAt: 'desc' },
  skip: offset,
  take: pageSize,
});

// Find one — throws PrismaClientKnownRequestError (P2025) if not found
const user = await prisma.user.findUniqueOrThrow({
  where: { id },
});

// Create
const user = await prisma.user.create({
  data: { email, passwordHash, name },
});

// Update
const user = await prisma.user.update({
  where: { id },
  data: { name },
});

// Delete (hard)
await prisma.user.delete({ where: { id } });

// Upsert
const user = await prisma.user.upsert({
  where: { email },
  update: { name },
  create: { email, name },
});
```

---

## Relation Loading: `include` vs `select`

**`include`** — fetch the record plus specified related records:

```ts
const user = await prisma.user.findUniqueOrThrow({
  where: { id },
  include: { transactions: true },
});
```

**`select`** — fetch only the specified fields:

```ts
const user = await prisma.user.findUniqueOrThrow({
  where: { id },
  select: { id: true, email: true, name: true },
});
```

`include` and `select` cannot be used together on the same query.

---

## Transactions

Use `$transaction` for multi-step writes that must succeed or fail atomically:

```ts
const [deletedPosts, deletedUser] = await prisma.$transaction([
  prisma.post.deleteMany({ where: { authorId: userId } }),
  prisma.user.delete({ where: { id: userId } }),
]);
```

For interactive transactions (where the next query depends on the result of the previous):

```ts
const result = await prisma.$transaction(async (tx) => {
  const user = await tx.user.create({ data: { email } });
  const account = await tx.account.create({ data: { userId: user.id } });
  return { user, account };
});
```

---

## Error Handling

Catch Prisma errors at the service layer and re-throw as typed application errors:

| Prisma error code | Meaning | Re-throw as |
|---|---|---|
| `P2025` | Record not found (`findUniqueOrThrow`, `update`, `delete`) | `NotFoundError` |
| `P2002` | Unique constraint violation | `ConflictError` |

```ts
import { Prisma } from '@prisma/client';

try {
  return await this.db.user.findUniqueOrThrow({ where: { id } });
} catch (err) {
  if (err instanceof Prisma.PrismaClientKnownRequestError) {
    if (err.code === 'P2025') throw new NotFoundError(`User ${id} not found`);
    if (err.code === 'P2002') throw new ConflictError('Email already in use');
  }
  throw err;
}
```
