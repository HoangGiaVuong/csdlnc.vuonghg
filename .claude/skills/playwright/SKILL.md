---
name: playwright
description: Playwright reference for test planners and E2E test writers. Scope/CAN/CANNOT boundary (planning), storageState auth reuse, test isolation model, then full API — locators, navigation, interactions, assertions, and network interception.
user-invocable: false
---

## Scope (read this section when planning)

### What Playwright CAN test

- Full user flows crossing layers — browser → API → database and back
- URL and page title after navigation
- Visible content and element state (text, enabled/disabled, visible/hidden)
- Network responses via `page.waitForResponse`
- Browser navigation outcomes (redirects, back/forward)
- Auth flows that involve real cookies and session management

### What Playwright CANNOT replace — plan these at unit/integration layer

| Cannot replace | Use instead |
|---|---|
| Business logic verification | Vitest unit test |
| HTTP contract (status codes, response body shape) | Supertest route test |
| Component rendering detail (conditional UI, prop-driven output) | React Testing Library |
| Isolated service logic | Vitest service unit test |

E2E tests are reserved for integration risk — flows where the interaction between layers is the thing that can break. Do not use Playwright for things already tested at a cheaper layer.

---

## Auth Session Reuse (`storageState`)

Logging in through the UI in every test is slow and fragile. Use `storageState` to save and restore authenticated browser sessions.

**Setup — create one `storageState` file per user role:**

```ts
// e2e/auth.setup.ts
import { test as setup } from '@playwright/test'

setup('create admin auth', async ({ page }) => {
  await page.goto('/login')
  await page.getByLabel('Email').fill('admin@example.com')
  await page.getByLabel('Password').fill('password')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.waitForURL('/dashboard')
  await page.context().storageState({ path: 'storageState/admin.json' })
})
```

**Usage — reference the saved state in `playwright.config.ts`:**

```ts
use: {
  storageState: 'storageState/admin.json',
}
```

Or per test file:
```ts
test.use({ storageState: 'storageState/admin.json' })
```

Plan auth-dependent scenarios to share a `storageState` fixture — one file per role is sufficient.

---

## Test Isolation

- Each test gets a **clean browser context** by default (no shared cookies or localStorage between tests)
- DB state is **not** automatically reset — plan `beforeEach` / `afterEach` for any DB fixtures the scenario requires
- Plan explicitly which DB records each scenario needs and who creates/cleans them up

---

## Locator API

Prefer accessible locators. Use CSS selectors or `getByTestId` only as a last resort.

```ts
// Role-based (preferred — mirrors screen reader semantics)
page.getByRole('button', { name: 'Submit' })
page.getByRole('link', { name: 'Dashboard' })
page.getByRole('heading', { name: /welcome/i })
page.getByRole('textbox', { name: 'Email' })
page.getByRole('combobox', { name: 'Country' })

// Label-based
page.getByLabel('Email')
page.getByLabel('Password')

// Text and placeholder
page.getByText('Welcome back')
page.getByPlaceholder('Search...')

// Test ID (fallback — requires data-testid attribute)
page.getByTestId('submit-btn')

// CSS selector (last resort)
page.locator('.nav-item')
page.locator('#main-content')
```

### Scoped locators

```ts
const card = page.locator('.product-card').first()
const title = card.getByRole('heading')
```

### Chaining

```ts
await page.getByRole('listitem').filter({ hasText: 'Widget' }).getByRole('button', { name: 'Delete' }).click()
```

---

## Navigation and Interaction

```ts
// Navigate
await page.goto('/login')
await page.goto('http://localhost:3000/dashboard')

// Fill inputs
await page.getByLabel('Email').fill('user@example.com')
await page.getByLabel('Password').fill('secret')

// Click
await page.getByRole('button', { name: 'Sign in' }).click()

// Select option
await page.getByRole('combobox', { name: 'Country' }).selectOption('US')

// Check/uncheck
await page.getByRole('checkbox', { name: 'Remember me' }).check()
await page.getByRole('checkbox', { name: 'Remember me' }).uncheck()

// Keyboard
await page.keyboard.press('Enter')
await page.keyboard.type('text')

// Wait for navigation to complete
await page.waitForURL('/dashboard')
await page.waitForURL(/dashboard/)
```

---

## Assertions (`expect` from `@playwright/test`)

All Playwright assertions are async — always `await` them.

```ts
// Page-level
await expect(page).toHaveURL('/dashboard')
await expect(page).toHaveURL(/dashboard/)
await expect(page).toHaveTitle('Dashboard — MyApp')

// Element presence and visibility
await expect(locator).toBeVisible()
await expect(locator).not.toBeVisible()
await expect(locator).toBeHidden()

// Text content
await expect(locator).toHaveText('Expected text')
await expect(locator).toHaveText(/partial match/i)
await expect(locator).toContainText('substring')

// Form state
await expect(input).toBeEnabled()
await expect(input).toBeDisabled()
await expect(input).toHaveValue('current value')
await expect(checkbox).toBeChecked()

// Count
await expect(page.getByRole('listitem')).toHaveCount(3)

// Attributes
await expect(locator).toHaveAttribute('href', '/profile')
```

---

## Waiting for Network Responses

```ts
// Wait for a specific endpoint to respond before asserting
const responsePromise = page.waitForResponse('/api/items')
await page.getByRole('button', { name: 'Load items' }).click()
const response = await responsePromise
expect(response.status()).toBe(200)

// Wait for any matching response
const response = await page.waitForResponse(
  resp => resp.url().includes('/api/items') && resp.status() === 200
)
```

---

## Test Structure

```ts
import { test, expect } from '@playwright/test'

test.describe('Login flow', () => {
  test.beforeEach(async ({ page }) => {
    // per-test setup
  })

  test('redirects to dashboard on valid credentials', async ({ page }) => {
    await page.goto('/login')
    await page.getByLabel('Email').fill('user@example.com')
    await page.getByLabel('Password').fill('password')
    await page.getByRole('button', { name: 'Sign in' }).click()
    await expect(page).toHaveURL('/dashboard')
    await expect(page.getByRole('heading', { name: /dashboard/i })).toBeVisible()
  })

  test('shows error message on invalid credentials', async ({ page }) => {
    await page.goto('/login')
    await page.getByLabel('Email').fill('user@example.com')
    await page.getByLabel('Password').fill('wrong')
    await page.getByRole('button', { name: 'Sign in' }).click()
    await expect(page.getByRole('alert')).toHaveText('Invalid credentials')
  })
})
```

---

## `playwright.config.ts` Key Settings

```ts
import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './e2e',
  baseURL: 'http://localhost:3000',
  use: {
    headless: true,
    storageState: 'storageState/user.json',  // default auth state
  },
  projects: [
    { name: 'chromium', use: { browserName: 'chromium' } },
  ],
})
```

---

## Execution

*This section is for the test execution agent — how to run Playwright from the CLI and interpret its output.*

### Running Playwright

```sh
# Full suite with per-test output (always use --reporter=list when reporting to the Orchestrator)
npx playwright test --reporter=list

# Scope to a specific spec file
npx playwright test e2e/auth.spec.ts --reporter=list

# Scope to a specific test by name pattern
npx playwright test --grep "user logs in" --reporter=list

# Headed mode (slower; useful in demo contexts)
npx playwright test --headed --reporter=list
```

### Interpreting Playwright Output (`--reporter=list`)

**Per-test result lines:**
```
✓  [chromium] › auth.spec.ts:12:3 › user logs in and lands on dashboard (1.2s)
✗  [chromium] › auth.spec.ts:24:3 › shows error on bad password
```

**Failure block:**
```
  1) auth.spec.ts:24:3 › shows error on bad password ─────────────

    Error: expect(locator).toBeVisible()

    Locator: getByRole('alert')
    Expected: visible
    Received: hidden

      24 |   await expect(page.getByRole('alert')).toBeVisible()
         |                                         ^

    Call log:
      - expect.toBeVisible with timeout 5000ms
      - waiting for getByRole('alert')

    Attachment: screenshot at test-results/auth-shows-error/screenshot.png
    Attachment: trace at test-results/auth-shows-error/trace.zip
```

**Final summary:**
```
5 passed, 2 failed (12s)
```

### Three Failure Categories — Report Which Applies

| Category | Symptoms | Root cause |
|---|---|---|
| **Browser launch failure** | `Error: browserType.launch:` before any tests run | Playwright browsers not installed; run `npx playwright install` |
| **Navigation timeout** | `TimeoutError: page.goto: Timeout 30000ms exceeded` | App not running at `baseURL`; server not started |
| **Assertion failure** | `Error: expect(locator).toBeVisible()` with expected/received | App bug or wrong locator in the test |

Always identify and report which category applies — the Orchestrator routes fixes differently for each.

### Screenshot and Trace Locations

- Screenshots: `test-results/<test-title-slug>/screenshot.png`
- Traces: `test-results/<test-title-slug>/trace.zip`
- Open trace: `npx playwright show-trace test-results/<test-title-slug>/trace.zip`
```
