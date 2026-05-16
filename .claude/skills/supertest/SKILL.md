---
name: supertest
description: Supertest reference for test planners and backend test writers. Scope/CAN/CANNOT boundary (planning), DB fixture implications, then full API — request methods, headers, body, and assertion patterns.
user-invocable: false
---

## Scope (read this section when planning)

### What Supertest CAN test

- Full HTTP contract of an Express route: status code, response body shape, response headers
- Authentication and authorisation enforcement (JWT validation, role checks via middleware)
- Request validation error responses
- Any behaviour observable at the HTTP boundary

### What Supertest CANNOT test — plan these at a different layer

| Cannot test | Use instead |
|---|---|
| Business logic in isolation | Vitest service unit test |
| Browser behaviour, UI rendering, navigation | Playwright |
| Real email sends, third-party API calls | Mock those services in the test setup |

---

## Test Database Implications (for planning)

Supertest hits real route handlers. If a handler queries the database, the test requires a test database.

When planning each scenario, specify:
- **Fixtures required:** which records must exist before the test (e.g., "seeded user with role `admin`")
- **Absent records:** which records must not exist (e.g., "no user with this email")
- **Side effects:** does the test create, modify, or delete records? (requires teardown)

Teardown between tests prevents state bleed — plan explicitly which fixtures each scenario needs.

---

## Setup Pattern

```ts
import request from 'supertest'
import { app } from '../../src/app'   // Express app instance — do NOT call .listen()
```

Supertest starts its own server internally. Pass the `app` directly — never `.listen()` before passing.

---

## Making Requests

```ts
// HTTP methods
request(app).get('/api/resource')
request(app).post('/api/resource')
request(app).put('/api/resource/1')
request(app).patch('/api/resource/1')
request(app).delete('/api/resource/1')
```

### Setting headers

```ts
request(app)
  .get('/api/profile')
  .set('Authorization', `Bearer ${token}`)
  .set('Accept', 'application/json')
```

### Sending a request body

```ts
request(app)
  .post('/api/items')
  .send({ name: 'widget', price: 9.99 })
  // .send() automatically sets Content-Type: application/json
```

### Query string parameters

```ts
request(app)
  .get('/api/items')
  .query({ page: 1, limit: 10 })
  // produces: /api/items?page=1&limit=10
```

---

## Assertions

### Inline (chainable)

```ts
const res = await request(app)
  .post('/api/items')
  .send({ name: 'widget' })
  .expect(201)                          // assert status code
  .expect('Content-Type', /json/)       // assert header (regex or string)
```

### On the response object (use with Vitest `expect`)

```ts
const res = await request(app)
  .post('/api/items')
  .set('Authorization', `Bearer ${token}`)
  .send({ name: 'widget' })

expect(res.status).toBe(201)
expect(res.body).toMatchObject({
  id: expect.any(Number),
  name: 'widget',
})
expect(res.headers['content-type']).toMatch(/json/)
```

Prefer the response object form — it gives clearer failure messages from Vitest.

---

## Complete Route Test Pattern

```ts
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import request from 'supertest'
import { app } from '../../src/app'
import { createTestUser, deleteTestUser, generateToken } from '../helpers'

describe('POST /api/items', () => {
  let token: string
  let userId: number

  beforeEach(async () => {
    const user = await createTestUser({ role: 'member' })
    userId = user.id
    token = generateToken(user)
  })

  afterEach(async () => {
    await deleteTestUser(userId)
  })

  it('creates item and returns 201 with the new item', async () => {
    const res = await request(app)
      .post('/api/items')
      .set('Authorization', `Bearer ${token}`)
      .send({ name: 'widget' })

    expect(res.status).toBe(201)
    expect(res.body).toMatchObject({ id: expect.any(Number), name: 'widget' })
  })

  it('returns 400 when name is missing', async () => {
    const res = await request(app)
      .post('/api/items')
      .set('Authorization', `Bearer ${token}`)
      .send({})

    expect(res.status).toBe(400)
    expect(res.body).toMatchObject({ error: expect.any(String) })
  })

  it('returns 401 when Authorization header is missing', async () => {
    const res = await request(app)
      .post('/api/items')
      .send({ name: 'widget' })

    expect(res.status).toBe(401)
  })
})
```
