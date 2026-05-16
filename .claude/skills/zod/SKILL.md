---
name: zod
description: Zod schema validation reference for backend implementation. Load when writing request validation — schema primitives, object schemas, type inference, safeParse usage, and validation middleware pattern.
user-invocable: false
---

## Purpose

Zod is used for all request input validation in the backend. Every endpoint that accepts a request body or query parameters has a Zod schema. Schemas are co-located with their route file and serve as the single source of truth for both runtime validation and TypeScript types.

---

## Schema Primitives

```ts
import { z } from 'zod';

z.string()
z.number()
z.boolean()
z.date()
z.enum(['INCOME', 'EXPENSE'])    // string union from an array
z.literal('admin')               // exact value match
```

---

## Object Schemas

```ts
const CreateTransactionSchema = z.object({
  description: z.string().min(1).max(255),
  amount:      z.number().positive(),
  type:        z.enum(['INCOME', 'EXPENSE']),
  date:        z.string().datetime(),          // ISO 8601 string
  categoryId:  z.string().uuid().optional(),
});
```

---

## Modifiers

| Modifier | Meaning |
|---|---|
| `.optional()` | Field may be absent (`undefined` is allowed) |
| `.nullable()` | Field value may be `null` |
| `.default(value)` | Use `value` when the field is absent |

`.optional()` and `.nullable()` are not the same — use the one that matches the contract.

---

## String Constraints

```ts
z.string().min(1)               // non-empty
z.string().min(8).max(128)      // length range
z.string().email()              // valid email format
z.string().uuid()               // valid UUID format
z.string().regex(/^[A-Z]/)      // custom pattern
z.string().datetime()           // ISO 8601 datetime
```

---

## Number Constraints

```ts
z.number().int()                // integer only
z.number().positive()           // > 0
z.number().min(0)               // >= 0
z.number().max(1_000_000)       // upper bound
z.number().int().min(1)         // combinable
```

---

## Type Inference

Derive the TypeScript type from the Zod schema — never write a separate interface that duplicates it:

```ts
const CreateUserSchema = z.object({
  email:    z.string().email(),
  password: z.string().min(8),
  name:     z.string().min(1).max(100),
});

type CreateUserRequest = z.infer<typeof CreateUserSchema>;
// { email: string; password: string; name: string }
```

Export both the schema and the inferred type from the same file.

---

## `safeParse` vs `parse`

Always use `safeParse` in validation middleware — it returns a result object and never throws:

```ts
const result = schema.safeParse(req.body);

if (!result.success) {
  // result.error.errors is an array of ZodIssue objects
  // each has: message, path (array of field names), code
}

if (result.success) {
  // result.data is fully typed
}
```

`parse` throws a `ZodError` on failure — only use `parse` where the calling code is already inside a try/catch and the error will be handled.

---

## Validation Middleware Pattern

Create a `validate` factory function that wraps a Zod schema into Express middleware:

```ts
import { RequestHandler } from 'express';
import { ZodSchema, ZodError } from 'zod';

export const validate = (schema: ZodSchema): RequestHandler =>
  (req, res, next) => {
    const result = schema.safeParse(req.body);
    if (!result.success) {
      const details = extractFieldErrors(result.error);
      next(new ValidationError('Validation failed', details));
      return;
    }
    req.body = result.data;  // replace raw body with parsed, typed data
    next();
  };

function extractFieldErrors(error: ZodError): Record<string, string[]> {
  return error.errors.reduce<Record<string, string[]>>((acc, issue) => {
    const field = issue.path.join('.');
    if (!acc[field]) acc[field] = [];
    acc[field].push(issue.message);
    return acc;
  }, {});
}
```

Apply the middleware to routes before the controller:

```ts
router.post('/', validate(CreateTransactionSchema), asyncHandler(transactionController.create));
```

---

## Schema Co-location

Schemas live in the same directory as their route file, in a `schemas/` subdirectory or alongside the route:

```
src/routes/
  transactions.ts
  transactions.schema.ts    ← schema + inferred types for this route
```

Schemas are not centralised in a global `schemas/` directory — they belong to the route that uses them.
