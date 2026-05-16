---
name: backend-test-writing-best-practices
description: Layer-specific guidance for writing backend tests — what belongs in route tests vs service unit tests, HTTP contract assertions, isolation from DB and HTTP layers, file structure, and when a test database is required.
user-invocable: false
---

## Two Layers, Two Concerns

Backend tests are split into two distinct layers. Never mix concerns across them.

| Layer | Tool | Verifies |
|---|---|---|
| Route test | Supertest | Full HTTP contract: status code, response body, error responses |
| Service unit test | Vitest + mocks | Business logic in isolation from HTTP and the database |

---

## Route Tests — Verify the Full HTTP Contract

A route test sends a real HTTP request through the Express app and asserts the response.

**Assert on every scenario:**
- Status code — always
- Response body shape — use `toMatchObject` to assert the fields the client depends on; do not require an exact match on every field
- Error body format — assert it matches the API spec (e.g., `{ error: 'Not found' }`)

```ts
it('returns 201 with the created resource', async () => {
  const res = await request(app)
    .post('/api/items')
    .set('Authorization', `Bearer ${token}`)
    .send({ name: 'widget' })
  expect(res.status).toBe(201)
  expect(res.body).toMatchObject({ id: expect.any(Number), name: 'widget' })
})

it('returns 400 with error message when name is missing', async () => {
  const res = await request(app)
    .post('/api/items')
    .set('Authorization', `Bearer ${token}`)
    .send({})
  expect(res.status).toBe(400)
  expect(res.body).toMatchObject({ error: expect.any(String) })
})
```

**Do NOT assert in route tests:**
- Database contents after the request — that is a service-layer concern
- Which service method was called — that is an implementation detail
- Internal variables or state

---

## Service Unit Tests — Verify Business Logic in Isolation

A service test calls the service function directly. No HTTP layer. All external dependencies are mocked.

```ts
// Arrange — mock Prisma at the module boundary
vi.mock('../../lib/prisma', () => ({
  prisma: {
    item: {
      create: vi.fn().mockResolvedValue({ id: 1, name: 'widget' }),
    },
  },
}))

it('returns the created item', async () => {
  const result = await itemService.create({ name: 'widget' })
  expect(result).toMatchObject({ id: 1, name: 'widget' })
})

it('throws NotFoundError when item does not exist', async () => {
  mockPrisma.item.findUnique.mockResolvedValue(null)
  await expect(itemService.findById(99)).rejects.toThrow(NotFoundError)
})
```

**Assert mock call arguments when the contract IS the call:**

If the service is required to enqueue a message or send an email, asserting that the mock was called with the correct arguments is a correct observable-output assertion — it is not testing an implementation detail.

```ts
it('sends a welcome email with the user email address', async () => {
  await userService.create({ email: 'new@example.com', password: 'pw' })
  expect(mockMailer.send).toHaveBeenCalledWith(
    expect.objectContaining({ to: 'new@example.com', template: 'welcome' })
  )
})
```

---

## Never Test Implementation Details

Test what the unit produces or throws — not which internal methods it calls.

```ts
// BAD — testing that a private method was called
expect(userService._hashPassword).toHaveBeenCalled()

// GOOD — testing the observable output
expect(result.passwordHash).not.toBe('plaintext')
```

The exception: when the contract IS the call (see "Assert mock call arguments" above).

---

## File Structure Conventions

```
src/
  __tests__/
    routes/
      items.test.ts        ← one file per route file
      users.test.ts
    services/
      itemService.test.ts  ← one file per service file
      userService.test.ts
```

One test file per source file. Test files mirror the directory structure of the source they cover.

---

## Test Database Requirement (Route Tests)

Route tests hit real route handlers that query a database. A test database is required — do not mock Prisma in route tests.

- Declare DB fixtures in `beforeEach`
- Clean up in `afterEach` (delete in dependency order)
- See the `prisma-test-setup` skill for full isolation patterns

```ts
beforeEach(async () => {
  testUser = await prisma.user.create({ data: { email: 'test@example.com', passwordHash: 'x' } })
})

afterEach(async () => {
  await prisma.item.deleteMany()
  await prisma.user.deleteMany()
})
```
