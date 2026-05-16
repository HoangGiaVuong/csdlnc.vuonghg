---
name: vitest
description: Vitest reference for test planners and test writers. Scope/CAN/CANNOT boundary (planning), then full API — describe/it structure, vi.mock/vi.fn/vi.spyOn mocking, lifecycle hooks, async patterns, and expect assertions.
user-invocable: false
---

## Scope (read this section when planning)

### What Vitest CAN test

- Pure functions and business logic
- Async service methods with mocked dependencies (Prisma client, HTTP clients, external modules)
- React component rendering via `@testing-library/react`
- Module interactions when all external dependencies are mocked at the boundary of the unit under test

### What Vitest CANNOT test — plan these at a different layer

| Cannot test | Use instead |
|---|---|
| Real HTTP endpoints | Supertest (route/integration tests) |
| Real database interactions | Mock Prisma, or use a test DB with Prisma test setup |
| Browser behaviour, navigation, visual appearance | Playwright |
| File system, OS, network at the socket level | Bash / environment setup |

---

## Test File Structure

```ts
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'

describe('ServiceName or ComponentName', () => {
  beforeEach(() => {
    // per-test setup — runs before each it()
  })

  afterEach(() => {
    vi.clearAllMocks()  // reset mock state between tests
  })

  it('returns X when Y', async () => {
    // Arrange
    const input = ...

    // Act
    const result = await myFunction(input)

    // Assert
    expect(result).toEqual(expectedValue)
  })
})
```

**Naming rule:** Test names describe the behaviour being verified, not the method being called.
- Good: `'returns 404 when user is not found'`
- Bad: `'test getUserById'`

---

## Mocking API

### Module mock — `vi.mock`

Replaces an entire module with an auto-mock or a factory. Must be called at the top level of the file (Vitest hoists it automatically).

```ts
// Auto-mock (all exports become vi.fn())
vi.mock('../services/email.service')

// Factory form — explicit mock shape
vi.mock('../lib/prisma', () => ({
  default: {
    user: {
      findUnique: vi.fn(),
      create: vi.fn(),
    },
  },
}))
```

### Standalone mock function — `vi.fn()`

```ts
const mockFn = vi.fn()

// Configure return values
mockFn.mockReturnValue('sync value')
mockFn.mockResolvedValue({ id: 1 })       // returns a resolved Promise
mockFn.mockRejectedValue(new Error('oops')) // returns a rejected Promise

// Replace entire implementation
mockFn.mockImplementation((arg) => arg * 2)

// One-time return value
mockFn.mockReturnValueOnce('first call only')
```

### Spy on existing method — `vi.spyOn`

```ts
import * as emailService from '../services/email.service'

const spy = vi.spyOn(emailService, 'sendWelcomeEmail')
spy.mockResolvedValue(undefined)  // prevent actual send

// After test
spy.mockRestore()  // restore original implementation
```

### Resetting mocks

```ts
vi.clearAllMocks()   // reset call counts and return values; keep mock in place
vi.resetAllMocks()   // clear + remove configured implementations
vi.restoreAllMocks() // clear + restore spied originals (use with vi.spyOn)
```

Prefer `vi.clearAllMocks()` in `afterEach` for most cases.

---

## Lifecycle Hooks

```ts
beforeEach(() => { /* runs before each it() in this describe */ })
afterEach(() => { /* runs after each it() in this describe */ })
beforeAll(() => { /* runs once before all it() in this describe */ })
afterAll(() => { /* runs once after all it() in this describe */ })
```

Use `beforeAll` / `afterAll` for expensive one-time setup (e.g., database client initialization). Use `beforeEach` / `afterEach` for per-test state reset.

---

## Async Patterns

```ts
// Awaiting a resolved value
it('resolves with the user', async () => {
  const user = await userService.findById(1)
  expect(user).toEqual({ id: 1, name: 'Alice' })
})

// Asserting a rejected Promise
it('throws when user is not found', async () => {
  await expect(userService.findById(999)).rejects.toThrow('User not found')
})

// Asserting a resolved value inline
it('returns true for valid credentials', async () => {
  await expect(authService.verify('token')).resolves.toBe(true)
})
```

---

## Assertion API (`expect`)

### Value equality

```ts
expect(value).toBe(42)              // strict equality (===)
expect(value).toEqual({ a: 1 })     // deep equality
expect(value).toMatchObject({ a: 1 }) // partial object match (extra keys allowed)
expect(value).toBeNull()
expect(value).toBeUndefined()
expect(value).toBeTruthy()
expect(value).toBeFalsy()
```

### Strings and arrays

```ts
expect(str).toContain('substring')
expect(arr).toContain(item)
expect(arr).toHaveLength(3)
expect(arr).toEqual(expect.arrayContaining([1, 2]))
```

### Mock assertions

```ts
expect(mockFn).toHaveBeenCalled()
expect(mockFn).toHaveBeenCalledTimes(2)
expect(mockFn).toHaveBeenCalledWith('arg1', 'arg2')
expect(mockFn).toHaveBeenLastCalledWith('last arg')
expect(mockFn).not.toHaveBeenCalled()
```

### Errors

```ts
expect(() => syncFn()).toThrow('error message')
expect(() => syncFn()).toThrow(CustomError)
await expect(asyncFn()).rejects.toThrow('error message')
```

### Flexible matchers

```ts
expect(obj).toMatchObject({
  id: expect.any(Number),
  name: expect.any(String),
  createdAt: expect.any(Date),
})
```

---

## Execution

*This section is for the test execution agent — how to run Vitest from the CLI and interpret its output.*

### Running Vitest

```sh
# Single-pass execution — never use watch mode
npx vitest run

# Full per-test output (always use this flag when reporting to the Orchestrator)
npx vitest run --reporter=verbose

# Scope to a specific test file
npx vitest run src/__tests__/services/userService.test.ts

# Scope to a specific test name pattern
npx vitest run --testNamePattern="returns 404 when"
```

### Interpreting Vitest Output

**Per-file summary line:**
```
✓ src/__tests__/services/userService.test.ts (5 tests) 42ms
```

**Individual test results:**
```
✓ returns the created user with an id when input is valid
✗ returns 404 when user does not exist
```

**Failure block structure:**
```
✗ returns 404 when user does not exist
  AssertionError: expected 200 to deeply equal 404
    Expected: 404
    Received: 200
    at src/__tests__/services/userService.test.ts:28:18
```

**Final summary:**
```
Test Files  1 failed | 2 passed (3)
Tests       1 failed | 9 passed (10)
```

### Suite Startup Error vs Test Failure

These are different failure types — identify and report them differently.

**Suite startup error** — no tests ran at all:
```
Error: Cannot find module '../../lib/prisma'
  at ... (stack trace lines)
```
Symptoms: error appears before any `✓`/`✗` lines; no test count in output.

**Test failure** — suite ran; specific tests failed:
```
✗ returns 404 when user does not exist
  AssertionError: expected 200 to deeply equal 404
Test Files  1 failed | 2 passed (3)
```
Symptoms: `✓`/`✗` lines present; summary shows counts.
