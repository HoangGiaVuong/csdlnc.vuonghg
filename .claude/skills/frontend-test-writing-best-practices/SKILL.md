---
name: frontend-test-writing-best-practices
description: Methodology for writing frontend tests — test user-visible behaviour not internals, semantic queries, mock at the Axios boundary not at the hook level, meaningful assertions, file structure, and provider wrapping.
user-invocable: false
---

## Test User-Visible Behaviour — Not Internals

Assert what the user sees and can do: rendered text, enabled/disabled state, element presence, navigation outcome after an action.

```ts
// BAD — asserts on internal state and class names
expect(component.state.isLoading).toBe(false)
expect(button).toHaveClass('btn-primary')

// GOOD — asserts on what the user sees
expect(screen.getByRole('button', { name: /save/i })).toBeEnabled()
expect(screen.getByText('Item saved successfully')).toBeInTheDocument()
```

Never assert on:
- Internal React state or ref values
- CSS class names or inline style values — these are implementation details; a refactor can change them without breaking the feature, creating a false failure

---

## Query Elements Semantically

Query elements the way a user or screen reader finds them. Priority order (same as RTL's intent):

1. `getByRole` — preferred for interactive elements and headings
2. `getByLabelText` — for form inputs with `<label>`
3. `getByText` — for visible non-interactive text
4. `getByPlaceholderText` — fallback for unlabelled inputs
5. `getByTestId` — last resort only; requires `data-testid` and couples tests to markup

```ts
// BAD — coupled to implementation detail
screen.getByClassName('submit-button')
screen.getByTestId('email-input')

// GOOD — semantic
screen.getByRole('button', { name: /submit/i })
screen.getByLabelText('Email')
```

A test that uses CSS selectors will produce a false failure when the markup is refactored without changing user-visible behaviour. Use semantic queries to avoid this.

---

## Mock at the Network Boundary (Axios) — Not the Hook Level

If a component fetches data via a custom hook (`useItems`, `useAuth`, etc.), do NOT mock the hook. Mock the Axios call the hook makes.

```ts
// BAD — mocking the hook tests nothing about the hook ↔ component integration
vi.mock('../../hooks/useItems', () => ({
  useItems: () => ({ items: [{ id: 1, name: 'widget' }], loading: false }),
}))

// GOOD — mock Axios; the real hook runs; the component renders its output
vi.mock('axios')
mockedAxios.get.mockResolvedValue({ data: [{ id: 1, name: 'widget' }] })
```

The contract under test is: **if Axios returns X, the component renders Y**. Mocking at the hook level skips that contract entirely.

See the `axios-mock-pattern` skill for the complete Axios mock API.

---

## A Passing Test Must Mean the Feature Works for the User

A test with no meaningful assertion provides false confidence.

```ts
// BAD — no assertion; passes even if the component is broken
it('renders without crashing', () => {
  render(<ItemList />)
})

// GOOD — asserts the user can see the data
it('displays the item name when the API returns an item', async () => {
  mockedAxios.get.mockResolvedValue({ data: [{ id: 1, name: 'widget' }] })
  render(<ItemList />)
  await screen.findByText('widget')
})
```

Every test must assert at least one visible outcome the user can observe. Tests that pass despite a broken feature are worse than no tests — they hide regressions.

---

## File Structure Conventions

```
src/
  __tests__/
    components/
      ItemList.test.tsx      ← one file per component
      LoginForm.test.tsx
    flows/
      checkout-flow.test.tsx ← one file per integration flow
      auth-flow.test.tsx
```

One test file per component or flow. Test files mirror the structure of the source they cover.

---

## Provider Wrapping

Components that require Router, Context, or QueryClient must be wrapped at render time.

```ts
import { MemoryRouter } from 'react-router-dom'

render(
  <MemoryRouter initialEntries={['/items']}>
    <ItemList />
  </MemoryRouter>
)
```

If the project has a shared `renderWithProviders` helper, use it consistently — do not duplicate the wrapper setup in every test file. Look for it in `src/__tests__/utils/` or `src/test-utils/` before creating one.
