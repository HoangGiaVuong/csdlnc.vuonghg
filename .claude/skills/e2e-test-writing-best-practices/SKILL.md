---
name: e2e-test-writing-best-practices
description: Methodology for writing E2E tests — cover integration risk not unit coverage, complete user flows from the user's perspective, API seeding for deterministic data, Playwright auto-waiting over setTimeout, test isolation, and auth via storageState.
user-invocable: false
---

## E2E Tests Cover Integration Risk — Not Unit Coverage

An E2E test is warranted when the risk is in how layers connect: browser ↔ API ↔ database. It is NOT warranted when the risk is in a single function, component, or route.

| Scenario | Right layer |
|---|---|
| Login form shows validation error | RTL component test |
| POST /api/login returns 401 for bad password | Supertest route test |
| User enters credentials, clicks sign in, lands on dashboard | E2E |
| Dashboard renders item count from DB | E2E |
| `calculateTotal()` returns correct sum | Vitest unit test |

If a scenario is already covered at a cheaper layer, **do not duplicate it at E2E**. The duplicate adds no protection and multiplies suite cost.

E2E tests are reserved for:
- Full auth flows where real session/cookie state matters
- Multi-step workflows that cross the stack (create → edit → delete, or submit form → receive email)
- Flows where the integration between layers is the thing that can break

---

## Complete User Flows — Not Component Snapshots

One test = one complete user journey from an entry URL to a verifiable end outcome.

```ts
// BAD — this is an RTL test, not an E2E test
test('dashboard heading is visible', async ({ page }) => {
  await page.goto('/dashboard')
  await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible()
})

// GOOD — crosses layers; the integration is the risk
test('authenticated user sees their items on the dashboard', async ({ page }) => {
  // data seeded via API (see below)
  await page.goto('/dashboard')
  await expect(page.getByRole('listitem').filter({ hasText: 'My widget' })).toBeVisible()
})
```

---

## User Perspective — Navigate, Interact, Assert Visible Outcome

Every test follows the same three-phase structure from the user's point of view:

1. **Navigate** — go to the URL the user starts from
2. **Interact** — perform actions through the UI (click, type, select)
3. **Assert** — verify what the user can now see (URL, text, element state)

```ts
test('user creates an item and sees it in the list', async ({ page }) => {
  // Navigate
  await page.goto('/items')

  // Interact
  await page.getByRole('button', { name: 'Add item' }).click()
  await page.getByLabel('Item name').fill('My widget')
  await page.getByRole('button', { name: 'Save' }).click()

  // Assert visible outcome
  await expect(page).toHaveURL('/items')
  await expect(page.getByRole('listitem').filter({ hasText: 'My widget' })).toBeVisible()
})
```

---

## Test Data — Explicit and Deterministic

Seed required data before each test. Do not rely on data from a previous test — tests may run in any order. Clean up after each test to prevent state bleed.

**Use the `request` fixture to seed via API — faster and more reliable than creating through the UI:**

```ts
import { test, expect } from '@playwright/test'

test.beforeEach(async ({ request }) => {
  await request.post('/api/items', {
    data: { name: 'seed-item' },
    headers: { Authorization: `Bearer ${adminToken}` },
  })
})

test.afterEach(async ({ request }) => {
  // Clean up seeded data
  await request.delete('/api/items/all', {
    headers: { Authorization: `Bearer ${adminToken}` },
  })
})
```

For tests that need a specific record by ID:

```ts
test('user can delete their item', async ({ page, request }) => {
  const res = await request.post('/api/items', {
    data: { name: 'to-delete' },
    headers: { Authorization: `Bearer ${adminToken}` },
  })
  const { id } = await res.json()

  await page.goto('/items')
  await page.getByRole('button', { name: 'Delete to-delete' }).click()
  await expect(page.getByText('to-delete')).not.toBeVisible()
})
```

---

## No Arbitrary Delays

Playwright automatically waits for elements to be actionable before interacting with them. Never use `setTimeout` or `page.waitForTimeout` — they make tests slow and fragile.

```ts
// BAD — arbitrary delay; masks timing problems
await page.waitForTimeout(2000)
await page.getByRole('button').click()

// GOOD — explicit wait for the condition that matters
await page.waitForURL('/dashboard')
await page.getByRole('heading', { name: 'Dashboard' }).waitFor()
await page.getByRole('button', { name: 'Load items' }).click()
```

Use these explicit waits when Playwright's implicit waiting is not enough:
- `page.waitForURL('/path')` — URL has changed
- `page.waitForLoadState('networkidle')` — no pending network requests
- `locator.waitFor()` — element is attached and visible

---

## Test Isolation

Each test gets a **fresh browser context** by default — no shared cookies or localStorage between tests. This is Playwright's default and requires no configuration.

**Auth state is the only exception.** Save a logged-in session once and reuse it — do not log in through the UI in every test:

```ts
// e2e/auth.setup.ts — runs once before the suite
import { test as setup } from '@playwright/test'

setup('create admin session', async ({ page }) => {
  await page.goto('/login')
  await page.getByLabel('Email').fill('admin@example.com')
  await page.getByLabel('Password').fill('password')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.waitForURL('/dashboard')
  await page.context().storageState({ path: 'storageState/admin.json' })
})
```

Reference in `playwright.config.ts` or per describe block:

```ts
test.use({ storageState: 'storageState/admin.json' })
```

**DB state is NOT reset automatically.** Plan `beforeEach`/`afterEach` data cleanup explicitly for every test that writes to the database.

---

## Screenshot and Trace on Failure

Configure Playwright to capture screenshots and traces automatically — do not add manual `page.screenshot()` calls in test bodies.

```ts
// playwright.config.ts
use: {
  screenshot: 'only-on-failure',
  trace: 'on-first-retry',
}
```

On failure, the HTML report shows the screenshot and a link to the trace file. The trace viewer shows the full test timeline including network requests and DOM snapshots.
