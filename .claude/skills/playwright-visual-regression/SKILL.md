---
name: playwright-visual-regression
description: Playwright visual regression reference for test planners and visual regression test writers. What to snapshot and what not to (planning), then full API — toHaveScreenshot options (mask, threshold, clip, fullPage), breakpoints, stable-state waiting, and baseline management.
user-invocable: false
---

## Scope (read this section when planning)

### What visual regression tests CAN verify

- The visual appearance of a page or component matches a previously approved baseline
- Layout changes, missing elements, or unintended style changes introduced by code changes
- Responsive layout at specific viewport breakpoints

### What visual regression tests CANNOT reliably cover — do not plan these

| Cannot reliably cover | Reason |
|---|---|
| Dynamic content (timestamps, IDs, live data) | Changes on every run — must be masked or replaced with deterministic fixtures |
| Animations and transitions in progress | Pixel state is non-deterministic — snapshot only the final settled state |
| Loading/skeleton states | Transient — never snapshot a loading state |
| Business logic correctness | Use unit/integration tests for that |
| Behaviour (clicks, navigation) | Use Playwright E2E tests for that |

---

## What Is Worth Snapshotting (plan these)

- **Stable, meaningful UI states:** empty state, populated state, error state of a page or section
- **Key pages at specified viewport breakpoints** (e.g., 1280px desktop, 375px mobile)
- **Component variants that matter to design fidelity:** button sizes, form states, modal layouts, notification types

Each snapshot must capture exactly one logical visual state. Do not combine multiple states in a single screenshot.

---

## Core API

### Full-page snapshot

```ts
await expect(page).toHaveScreenshot('page-name.png')
```

### Element-scoped snapshot

```ts
await expect(page.locator('.component-selector')).toHaveScreenshot('component-name.png')
```

### Baseline behaviour

- **First run:** creates baseline files in `__snapshots__/` (alongside the spec file)
- **Subsequent runs:** compares pixel-by-pixel against the stored baseline
- A failing snapshot = a pixel difference was detected
- Failing does NOT mean the UI is wrong — it may be an intentional change

---

## Waiting for Stable State

Always ensure the page is in a stable, fully-rendered state before capturing. A screenshot taken during a transition will create a flaky baseline.

```ts
// Wait for network activity to settle
await page.waitForLoadState('networkidle')

// Wait for a specific element to be visible
await page.getByRole('heading', { name: 'Dashboard' }).waitFor()

// Wait for an animation to finish (if there is no reliable signal, add a data attribute)
await page.locator('[data-ready="true"]').waitFor()
```

---

## Masking Dynamic Regions

Any region that changes between test runs must be masked. Playwright replaces masked regions with a solid overlay before comparing.

```ts
await expect(page).toHaveScreenshot('dashboard.png', {
  mask: [
    page.locator('[data-testid="timestamp"]'),
    page.locator('.user-avatar'),
    page.locator('.live-ticker'),
  ],
})
```

Plan must identify which selectors require masking per scenario.

---

## Full Options Reference

```ts
await expect(page).toHaveScreenshot('name.png', {
  // Masking
  mask: [page.locator('.dynamic-region')],

  // Diff tolerance
  maxDiffPixels: 50,          // allow up to N pixels to differ (for anti-aliasing)
  threshold: 0.2,             // per-pixel colour distance tolerance (0 = exact, 1 = any)

  // Capture area
  fullPage: true,             // capture the full scrollable page (default: viewport only)
  clip: {                     // capture a specific bounding box
    x: 0,
    y: 0,
    width: 400,
    height: 200,
  },

  // Animation handling
  animations: 'disabled',    // disable CSS animations/transitions before capture
})
```

Use `maxDiffPixels` to tolerate minor rendering differences (sub-pixel anti-aliasing). Keep the value small — a large tolerance defeats the purpose.

---

## Multi-Breakpoint Coverage

For each page or component with breakpoint-specific layouts, capture a separate snapshot per breakpoint:

```ts
test('dashboard — desktop layout', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 720 })
  await page.goto('/dashboard')
  await page.waitForLoadState('networkidle')
  await expect(page).toHaveScreenshot('dashboard-desktop.png')
})

test('dashboard — mobile layout', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 })
  await page.goto('/dashboard')
  await page.waitForLoadState('networkidle')
  await expect(page).toHaveScreenshot('dashboard-mobile.png')
})
```

Each breakpoint uses a unique filename — never reuse the same name for different viewports.

---

## Baseline Management

**Baselines are source-controlled assets.** Commit `__snapshots__/` alongside the test files.

```sh
# Update baselines after an intentional UI change
npx playwright test --update-snapshots
```

After running with `--update-snapshots`, review the diff in the test report to confirm the changes are intentional before committing the new baselines.

**Plan must note when baselines need refreshing** — e.g., after a design system update, after a deliberate layout change to a snapshotted page.

---

## Complete Visual Regression Test Pattern

```ts
import { test, expect } from '@playwright/test'

test.describe('Dashboard visual regression', () => {
  test.use({ storageState: 'storageState/admin.json' })

  test('populated state — desktop', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 720 })
    await page.goto('/dashboard')
    await page.waitForLoadState('networkidle')
    // Mask dynamic content
    await expect(page).toHaveScreenshot('dashboard-populated-desktop.png', {
      mask: [page.locator('[data-testid="last-updated"]')],
      animations: 'disabled',
    })
  })

  test('empty state — desktop', async ({ page }) => {
    // Seed empty state via API before navigating
    await page.setViewportSize({ width: 1280, height: 720 })
    await page.goto('/dashboard')
    await page.waitForLoadState('networkidle')
    await expect(page).toHaveScreenshot('dashboard-empty-desktop.png', {
      animations: 'disabled',
    })
  })
})
```
