---
name: express-application-structure
description: Express application structure conventions for backend implementation. Load when writing routes, controllers, or middleware — defines resource-based router organisation, thin controller pattern, async error forwarding, and middleware ordering.
user-invocable: false
---

## Purpose

These conventions govern how the Express application is structured. They apply to every route, controller, and middleware file in the backend. The goal is strict separation: routing declares paths and middleware chains; controllers translate HTTP to service calls; services contain all business logic.

---

## Router Organisation

One router file per resource. Each router file:
- Instantiates its own `Router` instance
- Declares all routes for that resource
- Applies resource-specific middleware (validation schemas) on individual routes
- Is exported and mounted in the main application at a versioned prefix

```ts
// src/routes/users.ts
import { Router } from 'express';
import { authMiddleware } from '../middleware/auth';
import { validate } from '../middleware/validate';
import { CreateUserSchema } from './schemas/user.schema';
import { userController } from '../controllers/user.controller';

export const usersRouter = Router();

usersRouter.post('/', validate(CreateUserSchema), asyncHandler(userController.create));
usersRouter.get('/:userId', authMiddleware, asyncHandler(userController.getById));
```

```ts
// src/app.ts
app.use('/api/v1/users', usersRouter);
app.use('/api/v1/transactions', transactionsRouter);
```

---

## Controllers: Thin Translators

Controllers translate between HTTP and the service layer. They contain no business logic.

A controller method:
1. Extracts validated data from `req.body`, `req.params`, `req.query`, or `res.locals`
2. Calls the appropriate service method
3. Returns the result with an explicit status code and response shape

```ts
// src/controllers/user.controller.ts
export const userController = {
  create: async (req: Request, res: Response): Promise<void> => {
    const user = await userService.create(req.body);
    res.status(201).json({ data: user });
  },

  getById: async (req: Request, res: Response): Promise<void> => {
    const user = await userService.findById(req.params.userId);
    res.status(200).json({ data: user });
  },
};
```

Controllers never contain: validation logic, database calls, conditional business rules, or error response formatting.

---

## Async Error Forwarding

Express 4 does not catch errors thrown from async route handlers. Every async controller is wrapped with an `asyncHandler` utility that forwards thrown errors to the next error-handling middleware:

```ts
// src/middleware/async-handler.ts
import { RequestHandler } from 'express';

export const asyncHandler = (fn: RequestHandler): RequestHandler =>
  (req, res, next) => {
    Promise.resolve(fn(req, res, next)).catch(next);
  };
```

Apply to every route that uses an async handler:

```ts
router.post('/', validate(CreateUserSchema), asyncHandler(userController.create));
```

Without this wrapper, a thrown `AppError` inside an async controller will result in an unhandled promise rejection instead of being forwarded to the error middleware.

---

## Middleware Ordering

The order of middleware on a route is always:

```
auth middleware → validation middleware → controller
```

Never out of order. The rationale:
1. **Auth first**: reject unauthenticated requests before doing any other work
2. **Validation second**: reject malformed requests before reaching business logic
3. **Controller last**: receives only authenticated, validated, typed data

```ts
router.patch('/:userId', authMiddleware, validate(UpdateUserSchema), asyncHandler(userController.update));
```

---

## Response Shape

Every response sets its status code and body shape explicitly:

```ts
res.status(200).json({ data: result });      // success with body
res.status(201).json({ data: created });     // created
res.status(204).send();                       // success with no body
```

Response shapes conform to the cross-cutting contracts envelope:
- Success: `{ data: <payload> }` for single resources; `{ data: <array>, meta: { total, page, pageSize } }` for lists
- Error: handled exclusively by the error middleware; controllers never call `res.status(4xx)` or `res.status(5xx)`

---

## Service Injection

Services are instantiated once (module-level or in a DI container) and injected into controllers. They are never instantiated inside request handlers:

```ts
// Correct — instantiated once at module level
const userService = new UserService(prisma);

export const userController = {
  create: async (req, res) => {
    const user = await userService.create(req.body);
    ...
  },
};
```

```ts
// Incorrect — new instance per request
export const userController = {
  create: async (req, res) => {
    const userService = new UserService(prisma);  // ← wrong
    ...
  },
};
```
