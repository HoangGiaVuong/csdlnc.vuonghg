---
name: typescript-node-coding-standard
description: TypeScript/Node.js coding standard for backend implementation. Load when writing any backend TypeScript file — naming conventions, type discipline, code structure, and module organisation rules that apply to every file in the backend.
user-invocable: false
---

## Purpose

This standard applies to every TypeScript file in the backend. It is not optional and not context-dependent — the rules here apply whether writing a service, a controller, a middleware, a utility, or a schema.

---

## Naming

| Construct | Convention | Example |
|---|---|---|
| Variables and functions | `camelCase` | `getUserById`, `accessToken` |
| Classes and interfaces | `PascalCase` | `UserService`, `CreateUserRequest` |
| Constants | `SCREAMING_SNAKE_CASE` | `MAX_LOGIN_ATTEMPTS`, `JWT_EXPIRY` |
| File names | `kebab-case` | `user-service.ts`, `auth-middleware.ts` |
| Directories | `kebab-case` | `src/services/`, `src/routes/` |

Functions are named for what they **return** or **do** — not for their implementation. `getUserById` is correct. `fetchFromDatabase` is not.

---

## Variables and Declarations

- `const` by default for all declarations
- `let` only when a variable must be reassigned — state it as a comment if the reason is not obvious
- `var` is never used
- No unused imports, variables, or parameters — if a parameter is required by a signature but unused, prefix with `_` (e.g. `_next`)

---

## Functions

- One function does one thing
- Named for what it returns or does — the name is a complete description of the behaviour
- No magic numbers or magic strings — every literal that carries meaning is extracted as a named constant
- Early returns over nested conditionals:

```ts
// Correct
if (!user) return null;
return user.profile;

// Incorrect
if (user) {
  return user.profile;
} else {
  return null;
}
```

---

## Types

- All fields and all function signatures have explicit types — no implicit `any`, no inferred return types on exported functions
- `any` is never used — use `unknown` if the type is genuinely unknown and narrow it before use
- Exported types are declared as `interface`, not as inline `type` aliases or inlined in the function signature
- Types are co-located with the file that owns them — not centralised in a global `types/` directory unless the type is shared across multiple files

**Deriving types from Zod schemas:**

When a Zod schema defines the shape of a request or domain object, derive the TypeScript type from it — never write a separate interface that duplicates the schema:

```ts
// Correct
const CreateUserSchema = z.object({ email: z.string().email(), password: z.string().min(8) });
type CreateUserRequest = z.infer<typeof CreateUserSchema>;

// Incorrect — duplicates the schema
interface CreateUserRequest {
  email: string;
  password: string;
}
```

---

## Classes and Services

- Services are implemented as classes
- Dependencies (e.g. PrismaClient, other services) are injected via the constructor — never imported and instantiated inside methods
- All methods have explicit `public` or `private` visibility — no implicit public
- `async`/`await` is used throughout — no `.then()/.catch()` chains, no mixing of the two styles

```ts
export class UserService {
  constructor(private readonly db: PrismaClient) {}

  public async findById(id: string): Promise<User | null> {
    return this.db.user.findUnique({ where: { id } });
  }
}
```

---

## Error Classes

A typed error class hierarchy is used throughout the backend. The base class and subclasses are defined once and reused everywhere:

- `AppError` — base class; carries `statusCode: number` and `code: string`
- `ValidationError` — 400; code `VALIDATION_ERROR`
- `NotFoundError` — 404; code `NOT_FOUND`
- `UnauthorizedError` — 401; code `UNAUTHORIZED`
- `ConflictError` — 409; code `CONFLICT`

Raw errors from libraries (Prisma, JWT, etc.) are never propagated directly — they are caught at the layer boundary and re-thrown as the appropriate typed subclass.

---

## Module Organisation

- Each directory has a barrel export file (`index.ts`) that re-exports the public API of that directory
- Internal implementation files are not imported directly from outside the directory — only the barrel is imported
- One class or one cohesive set of related functions per file
- File name matches the primary export: `user-service.ts` exports `UserService`
