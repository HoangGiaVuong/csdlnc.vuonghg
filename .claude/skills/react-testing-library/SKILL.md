---
name: react-testing-library
description: React Testing Library reference for test planners and frontend test writers. Scope/CAN/CANNOT boundary (planning), query priority order, render/screen API, userEvent v14+ async interaction, findBy/waitFor async assertions, and jest-dom matchers.
user-invocable: false
---

## Scope (read this section when planning)

### What RTL CAN test

- Rendered output given props and initial state
- User interaction → rendered outcome (click button → modal appears, form submit → success message)
- Conditional rendering: loading state, error state, empty state, populated state
- Form validation feedback shown to the user

### What RTL CANNOT test — plan these at a different layer

| Cannot test | Use instead |
|---|---|
| Internal React state or ref values | Do not test — only test observable output |
| Real network calls (actual HTTP) | Mock axios/fetch with `vi.mock`, or use Playwright |
| Full URL navigation (address bar changes) | Mock `useNavigate`; or use Playwright for full flows |
| Visual appearance / pixel layout | Playwright visual regression |
| Browser-only APIs (geolocation, notifications) | Playwright |

---

## Query Priority Order

Always use the highest-priority query that applies. This mirrors how users and screen readers find elements.

| Priority | Query | When to use |
|---|---|---|
| 1 | `getByRole` | Interactive elements, headings, landmarks — preferred for almost everything |
| 2 | `getByLabelText` | Form inputs associated with a `<label>` |
| 3 | `getByPlaceholderText` | Inputs without labels (fallback only) |
| 4 | `getByText` | Non-interactive visible text |
| 5 | `getByDisplayValue` | Inputs with a current value |
| 6 | `getByTestId` | Last resort — requires `data-testid` attribute; couples test to implementation |

---

## Query Variants

| Variant | Throws if not found? | Returns | When to use |
|---|---|---|---|
| `getBy*` | Yes | Element | Element must be present right now |
| `queryBy*` | No (returns `null`) | Element or null | Assert element is **absent** |
| `findBy*` | Yes (rejects) | Promise\<Element\> | Element appears after async work |
| `getAllBy*` | Yes | Element[] | Multiple elements must be present |
| `queryAllBy*` | No (returns `[]`) | Element[] | Assert number or absence of multiple |
| `findAllBy*` | Yes (rejects) | Promise\<Element[]\> | Multiple elements appear after async work |

---

## Rendering and Querying

```ts
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

// Render component
render(<LoginForm onSubmit={mockSubmit} />)

// Query elements
const btn = screen.getByRole('button', { name: /sign in/i })
const emailInput = screen.getByLabelText('Email')
const heading = screen.getByRole('heading', { name: /welcome/i })
const errorMsg = screen.queryByText('Invalid credentials')  // may not exist yet

// Scope queries to a container
const form = screen.getByRole('form')
const submitBtn = within(form).getByRole('button', { name: /submit/i })
```

---

## User Interaction (userEvent v14+ — always async)

Always set up userEvent before interacting:

```ts
const user = userEvent.setup()
```

Then use it in your test:

```ts
// Click
await user.click(screen.getByRole('button', { name: /submit/i }))

// Type into an input (clears first if needed)
await user.type(screen.getByLabelText('Email'), 'user@example.com')

// Clear an input
await user.clear(screen.getByLabelText('Email'))

// Type after clearing
await user.clear(screen.getByLabelText('Email'))
await user.type(screen.getByLabelText('Email'), 'new@example.com')

// Select option in a <select>
await user.selectOptions(screen.getByRole('combobox', { name: /country/i }), 'US')

// Tab to next element
await user.tab()

// Keyboard events
await user.keyboard('{Enter}')
```

**Always `await` every userEvent call.** userEvent v14 is fully async.

---

## Async Assertions

Use `findBy*` or `waitFor` whenever an element appears after an async operation (data fetch, timer, animation completion):

```ts
// Wait for element to appear
const successMsg = await screen.findByText('Saved successfully')

// Wait for element to appear by role
const alert = await screen.findByRole('alert')
expect(alert).toHaveTextContent('An error occurred')

// Wait for a condition to be true
await waitFor(() => {
  expect(screen.getByRole('list')).toBeInTheDocument()
})

// Wait for element to disappear
await waitForElementToBeRemoved(() => screen.queryByText('Loading...'))
```

Do not use `setTimeout` or arbitrary delays. RTL's async utilities handle timing automatically.

---

## Common Matchers (`@testing-library/jest-dom`)

```ts
// Presence
expect(element).toBeInTheDocument()
expect(element).not.toBeInTheDocument()

// Visibility
expect(element).toBeVisible()
expect(element).not.toBeVisible()

// Form state
expect(input).toBeEnabled()
expect(input).toBeDisabled()
expect(input).toBeRequired()
expect(input).toHaveValue('current value')
expect(checkbox).toBeChecked()
expect(checkbox).not.toBeChecked()

// Text content
expect(element).toHaveTextContent('Expected text')
expect(element).toHaveTextContent(/partial regex/i)

// Attributes
expect(element).toHaveAttribute('href', '/dashboard')
expect(element).toHaveAttribute('aria-expanded', 'true')

// CSS class (avoid where possible — prefer semantic assertions)
expect(element).toHaveClass('active')
```

---

## Wrapping with Providers

If the component requires context providers (Router, ThemeProvider, QueryClient, etc.), wrap at render time:

```ts
import { MemoryRouter } from 'react-router-dom'

render(
  <MemoryRouter initialEntries={['/dashboard']}>
    <Dashboard />
  </MemoryRouter>
)
```

Or create a custom `renderWithProviders` helper that wraps all required providers — use this consistently across tests rather than repeating the wrapper setup.
