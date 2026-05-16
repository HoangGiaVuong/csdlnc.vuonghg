---
name: error-handling-patterns
description: Language-agnostic error handling patterns for layered backend architecture. Load when implementing any backend layer — defines boundary catching, typed error re-throwing, and the single error exit point principle.
user-invocable: false
---

## Purpose

Errors in a layered backend follow a single, consistent flow: raw errors are caught at the layer boundary where context is available, classified and re-thrown as typed application errors, and handled in one place that is the sole exit point for all error responses.

These patterns apply regardless of the language or framework in use.

---

## Core Principles

### 1. Catch at the boundary where context is known

The layer that calls a library or external dependency is the layer that has enough information to classify the error. Catch there — not above, not below.

- The data layer catches database errors and re-throws them as `NotFoundError`, `ConflictError`, etc.
- The auth layer catches token validation errors and re-throws them as `UnauthorizedError`
- The validation layer catches schema parse failures and re-throws them as `ValidationError` with field-level details

Raw errors from databases, ORMs, token libraries, or any external dependency never propagate past the layer that invoked them.

### 2. Re-throw as typed application errors

Every error that crosses a layer boundary must be typed. Typed errors carry:
- A **status code** — what HTTP status this maps to
- A **machine-readable code** — a string from the error code taxonomy (e.g. `NOT_FOUND`, `UNAUTHORIZED`)
- A **human-readable message** — what went wrong, safe to surface to the caller

Upper layers do not inspect raw error messages — they dispatch on the error type.

### 3. One exit point for error responses

A single error handler is the sole place in the application that sends error responses. No other layer, controller, or middleware sends an error response directly.

Unexpected errors (bugs, unhandled cases) are caught by the same handler and return a generic server error — without leaking internal details.

### 4. Every async function either handles or explicitly re-throws

Silent swallowing — catching an error and continuing as if nothing happened — is not permitted unless the swallow is intentional and documented.

---

## Pseudo-code Patterns

### Data layer — catch and reclassify

```
FUNCTION findById(id):
  TRY:
    record = db.findOne(table, where: { id })
    RETURN record
  CATCH RecordNotFoundError:
    THROW new NotFoundError("Resource " + id + " not found")
  CATCH UniqueConstraintError:
    THROW new ConflictError("Resource already exists")
  CATCH DatabaseError as err:
    LOG err  # unexpected — log for debugging
    THROW err  # let it propagate to the global error handler as a 500
```

### Auth middleware — catch and reclassify

```
FUNCTION authMiddleware(request, response, next):
  token = extractBearerToken(request.headers)
  IF token is null:
    CALL next(new UnauthorizedError("No token provided"))
    RETURN

  TRY:
    payload = tokenLibrary.verify(token, SECRET)
    request.context.user = payload
    CALL next()
  CATCH TokenExpiredError:
    CALL next(new UnauthorizedError("Token has expired"))
  CATCH InvalidTokenError:
    CALL next(new UnauthorizedError("Token is invalid"))
```

### Validation middleware — parse and reclassify

```
FUNCTION validationMiddleware(schema, request, response, next):
  result = schema.safeParse(request.body)
  IF result.success is false:
    fieldErrors = extractFieldLevelErrors(result.error)
    CALL next(new ValidationError("Validation failed", fieldErrors))
    RETURN
  request.body = result.data  # replace with parsed, typed data
  CALL next()
```

### Global error handler — single exit point

```
FUNCTION errorHandler(err, request, response, next):
  IF err is instanceof AppError:
    SEND response:
      status: err.statusCode
      body: { error: { code: err.code, message: err.message, details: err.details? } }
    RETURN

  # Unexpected error — do not leak internals
  LOG err  # full stack trace, server-side only
  SEND response:
    status: 500
    body: { error: { code: "INTERNAL_ERROR", message: "An unexpected error occurred" } }
```

---

## Error Type Taxonomy

| Type | Status | Code | When to use |
|---|---|---|---|
| `ValidationError` | 400 | `VALIDATION_ERROR` | Input does not meet schema or business constraints |
| `UnauthorizedError` | 401 | `UNAUTHORIZED` | Missing, invalid, or expired authentication |
| `ForbiddenError` | 403 | `FORBIDDEN` | Authenticated but not permitted to perform the action |
| `NotFoundError` | 404 | `NOT_FOUND` | Resource does not exist or is not visible to this user |
| `ConflictError` | 409 | `CONFLICT` | Operation would violate a uniqueness or state constraint |
| `AppError` (base) | varies | varies | Base class; all typed errors extend this |

---

## Error Response Shape

Error responses conform to the cross-cutting contracts envelope:

```
{
  "error": {
    "code": "<machine-readable code from taxonomy>",
    "message": "<human-readable description>",
    "details": { ... }   // optional; present on ValidationError for field-level messages
  }
}
```

The `details` field is only present on validation errors. All other error types return only `code` and `message`.
