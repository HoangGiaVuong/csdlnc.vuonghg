---
name: unit-test-writing-best-practices
description: Core methodology for writing unit tests — one behavioural assertion per test, naming by behaviour not method, AAA structure, full isolation, unambiguous failures, and mock boundary placement.
user-invocable: false
---

## One Behavioural Assertion Per Test

Each `it` block verifies exactly one observable outcome.

Multiple `expect` calls are acceptable when they all verify the same behaviour — for example, asserting both the return value shape and that a downstream mock was called with the correct args in response to the same action. What is NOT acceptable: bundling two distinct behaviours into one test.

```ts
// BAD — two distinct behaviours in one test
it('creates user and sends email', async () => {
  const user = await userService.create({ email: 'a@b.com' })
  expect(user.id).toBeDefined()
  expect(mockMailer.send).toHaveBeenCalled()  // separate concern
})

// GOOD — split into two tests
it('returns a user with an id when input is valid', async () => {
  const user = await userService.create({ email: 'a@b.com' })
  expect(user).toMatchObject({ id: expect.any(Number), email: 'a@b.com' })
})

it('sends a welcome email after user creation', async () => {
  await userService.create({ email: 'a@b.com' })
  expect(mockMailer.send).toHaveBeenCalledWith({ to: 'a@b.com', template: 'welcome' })
})
```

---

## Test Names — Describe Behaviour, Not Methods

Name format: `it('returns X when Y')` or `it('throws when Z is missing')`.

| Bad | Good |
|---|---|
| `it('calls createUser')` | `it('returns the created user with an id when input is valid')` |
| `it('tests the service')` | `it('throws AuthError when the token is expired')` |
| `it('getUserById works')` | `it('returns null when no user exists with that id')` |

The test name should make it possible to understand the failure from the CI log without reading the test body.

---

## Arrange-Act-Assert (AAA) — Always Explicit

Structure every test in three distinct phases. Never interleave them.

```ts
it('returns the hashed password on successful registration', async () => {
  // Arrange
  const input = { email: 'user@example.com', password: 'plaintext' }
  mockBcrypt.hash.mockResolvedValue('hashed_pw')

  // Act
  const result = await authService.register(input)

  // Assert
  expect(result.passwordHash).toBe('hashed_pw')
})
```

If the Arrange section is growing large, extract a named fixture helper rather than inlining complex setup.

---

## Full Isolation — No Shared Mutable State

Never assign test data to a `let` variable at `describe` scope and mutate it between tests.

```ts
// BAD — shared state leaks between tests
let user: User
beforeAll(async () => { user = await seedUser() })

// GOOD — fresh state per test
beforeEach(async () => {
  await prisma.user.deleteMany()
})
```

Reset mock state in `beforeEach`:

```ts
beforeEach(() => {
  vi.clearAllMocks()  // resets call counts and return values
})
```

---

## A Failing Test Is Unambiguous

The test name alone should identify exactly what broke. Avoid catch-all tests that assert many unrelated things — they produce unhelpful failure messages and hide the root cause.

```ts
// BAD — which assertion failed? CI log just says "user flow works"
it('user flow works', async () => {
  const user = await create()
  expect(user.id).toBeDefined()
  expect(user.email).toBe('a@b.com')
  expect(mockMailer.send).toHaveBeenCalled()
  expect(mockAudit.log).toHaveBeenCalled()
})

// GOOD — four tests, each with an unmissable name
it('assigns an id to the created user', ...)
it('preserves the email address on the created user', ...)
it('sends a welcome email after creation', ...)
it('writes an audit log entry after creation', ...)
```

---

## Mock at the Outermost Boundary of the Unit Under Test

Mock the dependency layer immediately outside the unit — no deeper.

| Unit under test | Mock at |
|---|---|
| Service that calls `prisma.user.create` | `prisma` client module |
| Route handler that calls `userService.create` | `userService` module |
| Utility function with no external deps | No mock needed |

```ts
// Testing a service — mock Prisma, not a method inside Prisma
vi.mock('../../src/lib/prisma', () => ({
  prisma: { user: { create: vi.fn(), findUnique: vi.fn() } },
}))

// Testing a route — mock the service, not Prisma inside it
vi.mock('../../src/services/userService', () => ({
  userService: { create: vi.fn(), findById: vi.fn() },
}))
```

**Do not mock methods on the unit under test itself.** If you need to isolate a path inside the unit, that is a sign the unit needs to be split.
