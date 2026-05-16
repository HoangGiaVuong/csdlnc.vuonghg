---
name: expressjs
description: Express.js API reference for backend implementation. Load when writing routes, middleware, or app setup — Router instantiation, middleware chaining, next(err) error forwarding, res.locals typing, and request data access.
user-invocable: false
---

## Purpose

This skill covers the Express.js API patterns used throughout the backend. It complements the `express-application-structure` skill (which covers organisation) by specifying the exact Express APIs to use.

---

## Router Instantiation and Mounting

`Router` is destructured from the `express` package:

```ts
import { Router } from 'express';

export const usersRouter = Router();
```

Routers are mounted in the main application at a versioned prefix:

```ts
// src/app.ts
import express from 'express';
import { usersRouter } from './routes/users';

const app = express();

app.use(express.json());  // parse JSON bodies — registered before all routes

app.use('/api/v1/users', usersRouter);
app.use('/api/v1/transactions', transactionsRouter);

app.use(errorHandler);  // error middleware registered last
```

---

## Middleware

A middleware function has the signature `(req, res, next)` and must either end the request or call `next()`:

```ts
import { RequestHandler } from 'express';

export const logMiddleware: RequestHandler = (req, res, next) => {
  console.log(`${req.method} ${req.path}`);
  next();  // pass control to the next middleware or route handler
};
```

**`next()` — continue to next middleware:**
Passes control to the next function in the chain.

**`next(err)` — forward to error handler:**
Any argument passed to `next()` bypasses the remaining middleware and routes and jumps directly to the error-handling middleware. This is the only way to forward errors to the error handler from inside a middleware or route.

```ts
export const authMiddleware: RequestHandler = (req, res, next) => {
  const token = req.headers.authorization?.split(' ')[1];
  if (!token) {
    next(new UnauthorizedError('No token provided'));  // ← forwards to error handler
    return;
  }
  // ...
};
```

**Never call `next()` after sending a response** — doing so will attempt to call the next handler after the response has been flushed, which causes an error.

---

## Error-Handling Middleware

An error handler must have **exactly four parameters**. Express identifies error-handling middleware by arity — a three-parameter function will not receive forwarded errors:

```ts
import { ErrorRequestHandler } from 'express';

export const errorHandler: ErrorRequestHandler = (err, req, res, next) => {
  if (err instanceof AppError) {
    res.status(err.statusCode).json({
      error: { code: err.code, message: err.message },
    });
    return;
  }
  console.error(err);
  res.status(500).json({ error: { code: 'INTERNAL_ERROR', message: 'An unexpected error occurred' } });
};
```

Register the error handler **after all routes** in `app.ts`. No other middleware or route handler sends error responses — all errors are forwarded to this handler via `next(err)`.

---

## `res.locals` Typing

Data attached to `res.locals` by middleware (e.g. the authenticated user) is typed via interface augmentation:

```ts
// src/types/express.d.ts
import { JwtPayload } from '../middleware/auth';

declare global {
  namespace Express {
    interface Locals {
      user: JwtPayload;
    }
  }
}
```

With this declaration, `res.locals.user` is fully typed throughout the codebase — no `any` casting needed.

---

## Request Data Access

| Data location | Access pattern |
|---|---|
| Path parameters | `req.params.userId` |
| Query string | `req.query.page` |
| Request body | `req.body` (requires `express.json()`) |
| Custom middleware data | `res.locals.user` |

After validation middleware runs, `req.body` contains the parsed and typed result from the Zod schema — not raw user input.

---

## Typed Request and Response

When the request body has a known type (after validation), use typed generics:

```ts
import { Request, Response } from 'express';
import { CreateUserRequest } from '../schemas/user.schema';

const create = async (req: Request<{}, {}, CreateUserRequest>, res: Response): Promise<void> => {
  const user = await userService.create(req.body);  // req.body is typed as CreateUserRequest
  res.status(201).json({ data: user });
};
```

Generic parameters for `Request<Params, ResBody, ReqBody, Query>` — specify only the positions that differ from the defaults.
