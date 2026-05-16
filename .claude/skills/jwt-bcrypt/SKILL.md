---
name: jwt-bcrypt
description: JWT and bcrypt reference for backend authentication implementation. Load when writing auth middleware, login, or registration logic — jwt.sign/verify API, token payload structure, auth middleware pattern, and bcrypt hash/compare usage.
user-invocable: false
---

## Purpose

This skill covers the `jsonwebtoken` and `bcrypt` APIs used for authentication. Apply these patterns when writing the auth service, registration and login handlers, and the JWT verification middleware.

---

## jsonwebtoken

### Signing a Token

```ts
import jwt from 'jsonwebtoken';

const token = jwt.sign(
  { sub: user.id },                         // payload — keep minimal
  process.env.JWT_SECRET!,                  // secret from environment variable
  { expiresIn: '7d' }                       // expiry: '1h', '7d', '30d', etc.
);
```

**Payload rules:**
- Use `sub` (subject) to store the user ID — this is the standard JWT claim for the principal
- Keep the payload minimal: only include what downstream handlers need to identify the user
- Never include the password hash, full user object, or sensitive fields
- `iat` (issued-at) is added automatically — do not include it manually

**Secret:**
- Loaded from `process.env.JWT_SECRET` — never hardcoded
- The same secret must be used for both signing and verification

---

### Verifying a Token

`jwt.verify` throws on failure — always wrap in try/catch:

```ts
import jwt, { TokenExpiredError, JsonWebTokenError } from 'jsonwebtoken';

try {
  const payload = jwt.verify(token, process.env.JWT_SECRET!) as JwtPayload;
  // payload.sub is the user ID
} catch (err) {
  if (err instanceof TokenExpiredError) {
    throw new UnauthorizedError('Token has expired');
  }
  if (err instanceof JsonWebTokenError) {
    throw new UnauthorizedError('Token is invalid');
  }
  throw err;  // unexpected — re-throw
}
```

**Error types:**
| Error class | When thrown |
|---|---|
| `TokenExpiredError` | Token's `exp` claim is in the past |
| `JsonWebTokenError` | Malformed token, invalid signature, wrong secret |

---

### Auth Middleware

```ts
import { RequestHandler } from 'express';
import jwt from 'jsonwebtoken';

export interface JwtPayload {
  sub: string;   // user ID
  iat: number;
  exp: number;
}

export const authMiddleware: RequestHandler = (req, res, next) => {
  const authHeader = req.headers.authorization;
  const token = authHeader?.startsWith('Bearer ') ? authHeader.slice(7) : null;

  if (!token) {
    next(new UnauthorizedError('No token provided'));
    return;
  }

  try {
    const payload = jwt.verify(token, process.env.JWT_SECRET!) as JwtPayload;
    res.locals.user = payload;
    next();
  } catch (err) {
    if (err instanceof jwt.TokenExpiredError) {
      next(new UnauthorizedError('Token has expired'));
    } else {
      next(new UnauthorizedError('Token is invalid'));
    }
  }
};
```

**Key points:**
- Extract the token from the `Authorization: Bearer <token>` header
- Attach the decoded payload to `res.locals.user` — not `req.user` — to stay within the typed `Locals` interface
- All failures call `next(err)` — never `res.status(401).json(...)` directly in the middleware
- After auth middleware runs, downstream handlers access the user ID via `res.locals.user.sub`

---

## bcrypt

### Hashing a Password

```ts
import bcrypt from 'bcrypt';

const SALT_ROUNDS = 10;

const passwordHash = await bcrypt.hash(plaintext, SALT_ROUNDS);
```

`SALT_ROUNDS = 10` is the standard for this project. Higher values increase hashing time exponentially — do not increase without benchmarking.

Always use the **async** `bcrypt.hash` — the synchronous `hashSync` blocks the event loop and is not used.

---

### Comparing a Password

```ts
const isMatch = await bcrypt.compare(plaintextAttempt, storedHash);

if (!isMatch) {
  throw new UnauthorizedError('Invalid credentials');
}
```

`bcrypt.compare` returns a boolean. Never compare passwords with `===` or any string comparison — always use `bcrypt.compare`.

---

### Security Rules

- The plaintext password is never logged, returned in a response, or persisted — only the hash is stored
- The hash is stored in the database; the plaintext is discarded immediately after hashing
- On login, the stored hash is retrieved and `bcrypt.compare` is called — the plaintext is compared in memory only and never re-stored
- Generic error messages are used on authentication failure — `'Invalid credentials'` rather than `'User not found'` or `'Wrong password'` to prevent user enumeration
