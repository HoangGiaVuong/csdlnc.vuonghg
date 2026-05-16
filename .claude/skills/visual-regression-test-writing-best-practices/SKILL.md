---
name: visual-regression-test-writing-best-practices
description: Methodology for writing visual regression tests — stable state before capture, masking dynamic content, one state per test, naming by page/variant/breakpoint, baseline management, and failure interpretation.
user-invocable: false
---

## Stable State Before Capture

A screenshot taken during a transition, load, or animation produces a flaky baseline. Always confirm the page is fully settled before calling `toHaveScreenshot`.

```ts
// Wait for network activity to settle
await page.waitForLoadState('networkidle')

// Wait for a specific element that confirms content is loaded
await page.getByRole('heading', { name: 'Dashboard' }).waitFor()

// Wait for a data-driven element (confirms rows rendered)
await page.getByRole('row').first().waitFor()
```

**Disable CSS animations and transitions** at capture time — this eliminates transition-frame noise:

```ts
await expect(page).toHaveScreenshot('dashboard.png', {
  animations: 'disabled',
})
```

**Never snapshot transient states:** loading spinners, skeleton screens, or any state that resolves within milliseconds. These are inherently non-deterministic and will produce flaky baselines.

---

## Dynamic Content Must Be Masked

Any region that changes between runs — timestamps, server-generated IDs, user avatars, live data — must be masked before comparison. Playwright replaces masked regions with a solid overlay.

```ts
await expect(page).toHaveScreenshot('dashboard.png', {
  animations: 'disabled',
  mask: [
    page.locator('[data-testid="last-updated"]'),
    page.locator('.user-avatar'),
    page.locator('[data-testid="record-id"]'),
  ],
})
```

Apply every mask listed in the plan section for that scenario. Do not omit masks even if the content appears stable in a local run — it will differ in CI.

**Alternative to masking:** seed deterministic fixture data via API before navigating to the page. If the DB record has a fixed ID and timestamp, there is nothing dynamic to mask.

---

## One Logical Visual State Per Test

Each `test` block captures exactly one state. Do not navigate through multiple states in one test.

```ts
// BAD — two states captured in sequence; if the second fails, which state regressed?
test('item list', async ({ page }) => {
  await page.goto('/items')
  await expect(page).toHaveScreenshot('items-empty.png')
  await page.getByRole('button', { name: 'Add item' }).click()
  await expect(page).toHaveScreenshot('items-modal-open.png')
})

// GOOD — one state per test
test('item list — empty state — desktop', async ({ page }) => {
  await page.goto('/items')
  await page.waitForLoadState('networkidle')
  await expect(page).toHaveScreenshot('items-empty-desktop.png', { animations: 'disabled' })
})

test('add item modal — open state — desktop', async ({ page }) => {
  await page.goto('/items')
  await page.getByRole('button', { name: 'Add item' }).click()
  await page.getByRole('dialog').waitFor()
  await expect(page).toHaveScreenshot('items-modal-desktop.png', { animations: 'disabled' })
})
```

---

## Test Naming — Page, State, Breakpoint

The test name must identify the failure context without reading the test body.

**Format:** `<page> — <state> — <breakpoint>`

| Good | Bad |
|---|---|
| `dashboard — populated state — desktop` | `dashboard snapshot` |
| `login form — error state — mobile` | `login page test` |
| `user profile — avatar uploaded — desktop` | `profile component` |

The snapshot filename mirrors the test name with hyphens: `dashboard-populated-desktop.png`.

---

## Auth Setup

Use `storageState` to inject an authenticated browser session. Do not log in through the UI in every test — it is slow and fragile.

```ts
test.describe('Dashboard visual regression', () => {
  test.use({ storageState: 'storageState/admin.json' })

  test('dashboard — populated state — desktop', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 720 })
    await page.goto('/dashboard')
    await page.waitForLoadState('networkidle')
    await expect(page).toHaveScreenshot('dashboard-populated-desktop.png', {
      animations: 'disabled',
      mask: [page.locator('[data-testid="last-updated"]')],
    })
  })
})
```

Reference the auth fixture path from the plan. Do not hard-code credentials.

---

## Baseline Management

Baselines live in `__snapshots__/` directories alongside the test files. **Commit them to source control** — they are source-controlled assets, not generated outputs.

**First run** creates baselines. Subsequent runs compare pixel-by-pixel.

**After intentional UI changes:**
```sh
npx playwright test --update-snapshots
```
After updating, review the diff in the Playwright HTML report to confirm every change is intentional before committing the new baseline files.

**When to plan a baseline refresh:** any design system update, deliberate layout change, or font/color token change affecting snapshotted pages requires a baseline update run.

---

## Interpreting Failures

A failing snapshot has exactly three possible causes:

| Cause | Action |
|---|---|
| Unintended visual regression | Investigate and fix the code change |
| Intentional UI change | Run `--update-snapshots`, review, commit |
| Environment difference (font rendering, OS subpixel) | Increase `maxDiffPixels` slightly — keep it small |

Use `animations: 'disabled'` and a small `maxDiffPixels` (2–5) to suppress rendering noise without masking real regressions:

```ts
await expect(page).toHaveScreenshot('page.png', {
  animations: 'disabled',
  maxDiffPixels: 2,
})
```

A large `maxDiffPixels` value defeats the purpose of the test. If you find yourself needing a large tolerance, the root cause is usually an unmasked dynamic region or an un-waited animation — fix those instead.
