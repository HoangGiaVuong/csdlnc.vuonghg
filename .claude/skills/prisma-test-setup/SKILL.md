---
name: prisma-test-setup
description: Test database setup and isolation patterns for Prisma in Vitest/Supertest suites — isolated DB URL, migrations, deleteMany teardown, transaction rollback, seed helpers, and client disconnect.
user-invocable: false
---

## Isolated Test Database

Never run tests against the development or production database. Use a dedicated test database configured via environment variable.

```
# .env.test
DATABASE_URL="postgresql://user:pass@localhost:5432/myapp_test"
```

Load `.env.test` before running tests. With Vitest, configure this in `vitest.config.ts`:

```ts
// vitest.config.ts
import { defineConfig } from 'vitest/config'

export default defineConfig({
  test: {
    env: {
      DATABASE_URL: 'postgresql://user:pass@localhost:5432/myapp_test',
    },
  },
})
```

Or use `dotenv` in a global setup file:

```ts
// vitest.setup.ts
import { config } from 'dotenv'
config({ path: '.env.test', override: true })
```

---

## Run Migrations Before the Suite

Apply pending migrations to the test database before any tests run. Use `prisma migrate deploy` (not `dev`) — `deploy` is idempotent and safe for CI.

```ts
import { execSync } from 'child_process'
import { beforeAll } from 'vitest'

beforeAll(() => {
  execSync('npx prisma migrate deploy', {
    env: { ...process.env },
    stdio: 'inherit',
  })
})
```

Place this in a shared setup file (e.g., `src/__tests__/setup.ts`) and reference it in `vitest.config.ts`:

```ts
test: {
  globalSetup: ['./src/__tests__/setup.ts'],
}
```

---

## Test Isolation — `deleteMany` Teardown (Recommended)

Delete all records after each test in reverse dependency order (children before parents). This is simple, reliable, and works with every database driver including SQLite.

```ts
import { prisma } from '../../lib/prisma'

afterEach(async () => {
  // Delete children before parents to avoid foreign key violations
  await prisma.post.deleteMany()
  await prisma.user.deleteMany()
})

afterAll(async () => {
  await prisma.$disconnect()
})
```

---

## Test Isolation — Transaction Rollback (PostgreSQL / MySQL)

For PostgreSQL or MySQL, wrapping each test in a transaction that is rolled back is faster than `deleteMany` on large schemas — no rows are written to disk.

```ts
import { prisma } from '../../lib/prisma'

beforeEach(async () => {
  await prisma.$executeRawUnsafe('BEGIN')
})

afterEach(async () => {
  await prisma.$executeRawUnsafe('ROLLBACK')
})

afterAll(async () => {
  await prisma.$disconnect()
})
```

**Note:** This pattern only works if every operation in the test uses the same database connection. If the application code creates its own Prisma client instance internally, the rollback will not capture those writes. In that case, use `deleteMany` teardown instead.

---

## Seeding Test Fixtures

Create typed helper functions for each model. Call them in `beforeEach` to set up the state each test requires.

```ts
import { prisma } from '../../lib/prisma'
import type { User } from '@prisma/client'

// Seed helper — caller can override any field
export async function seedUser(overrides: Partial<{ email: string; passwordHash: string }> = {}) {
  return prisma.user.create({
    data: {
      email: 'default@example.com',
      passwordHash: 'hashed',
      ...overrides,
    },
  })
}

export async function seedItem(userId: number, overrides: Partial<{ name: string }> = {}) {
  return prisma.item.create({
    data: {
      name: 'Default Item',
      userId,
      ...overrides,
    },
  })
}
```

Usage in a test file:

```ts
let testUser: User

beforeEach(async () => {
  testUser = await seedUser({ email: 'alice@example.com' })
})
```

---

## Complete Pattern: Route Test Suite with Prisma

```ts
import { PrismaClient } from '@prisma/client'
import request from 'supertest'
import { app } from '../../app'
import { seedUser } from '../helpers/seed'

const prisma = new PrismaClient()

afterEach(async () => {
  await prisma.item.deleteMany()
  await prisma.user.deleteMany()
})

afterAll(async () => {
  await prisma.$disconnect()
})

describe('POST /api/items', () => {
  it('creates an item and returns 201 with id', async () => {
    const user = await seedUser()
    const token = generateToken(user)

    const res = await request(app)
      .post('/api/items')
      .set('Authorization', `Bearer ${token}`)
      .send({ name: 'widget' })

    expect(res.status).toBe(201)
    expect(res.body).toMatchObject({ id: expect.any(Number), name: 'widget' })
  })

  it('returns 401 when no token is provided', async () => {
    const res = await request(app).post('/api/items').send({ name: 'widget' })
    expect(res.status).toBe(401)
  })
})
```
