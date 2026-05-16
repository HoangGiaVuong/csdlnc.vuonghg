---
name: ui-ux-best-practices
description: UI/UX implementation standards for frontend components. Load when writing any data-fetching component or form — three-state rendering, empty states, form validation, accessibility, and responsive layout rules.
user-invocable: false
---

## Purpose

This skill defines the UI/UX implementation standards applied to every user-facing component. Apply these rules when writing container components, forms, lists, and any component that shows data or accepts user input.

---

## Three-State Rendering

Every container component that fetches data must explicitly handle exactly three states. No implicit fallthrough, no missing branch:

```
FUNCTION DataContainer():
  IF isLoading:
    RENDER loading indicator (spinner or skeleton)
    RETURN

  IF error IS NOT NULL:
    RENDER error message (human-readable) + retry affordance
    RETURN

  RENDER the fetched data
```

In TSX:

```tsx
const TransactionListContainer = () => {
  // ... state and effect ...

  if (isLoading) return <LoadingSpinner />;
  if (error) return <ErrorMessage message={error} onRetry={refetch} />;
  return <TransactionList transactions={transactions} />;
};
```

All three branches are explicit. Never omit the loading or error branch. Never show a blank screen while data loads.

---

## Empty States

When a successful fetch returns zero items, render an explicit empty-state message. Never render a blank or invisible section:

```tsx
// Correct
if (transactions.length === 0) {
  return (
    <EmptyState
      message="No transactions yet"
      cta="Add your first transaction"
      onCtaClick={openAddModal}
    />
  );
}

// Incorrect — blank list, no user feedback
return <ul>{transactions.map(...)}</ul>;  // silently renders nothing
```

---

## Form Validation

Four rules for every form:

**1. Inline field-level error messages** — shown directly below the field that has the error, not at the top of the form:

```tsx
<div>
  <label htmlFor="email">Email</label>
  <input id="email" value={email} onChange={...} />
  {errors.email && <p className="text-sm text-red-600">{errors.email}</p>}
</div>
```

**2. Validation on blur** — validate each field when the user leaves it, not only on submit. This gives feedback before the user is forced to attempt a failed submission.

**3. Submit button state** — the submit button shows the in-flight state and cannot be double-submitted:

```tsx
<button type="submit" disabled={isSubmitting}>
  {isSubmitting ? 'Saving...' : 'Save'}
</button>
```

**4. API error zone** — non-validation errors from the API (network failure, server error, conflict) are shown in a dedicated error zone at the top of the form, not only logged to the console:

```tsx
{apiError && (
  <div role="alert" className="rounded border border-red-300 bg-red-50 p-3 text-sm text-red-700">
    {apiError}
  </div>
)}
```

---

## Focus Styles

All interactive elements (`button`, `a`, `input`, `select`, `textarea`) have visible `:focus-visible` styles. Use Tailwind's `focus-visible:ring-2 focus-visible:ring-offset-2` utilities. Never suppress focus outlines with `outline-none` without a visible replacement:

```tsx
// Correct
<button className="... focus-visible:ring-2 focus-visible:ring-blue-500 focus-visible:ring-offset-2">

// Incorrect — removes focus visibility entirely
<button className="... outline-none focus:outline-none">
```

---

## Semantic HTML

Use the correct semantic element for each purpose. Generic `<div>` and `<span>` are used only when no semantic element fits:

| Purpose | Correct element | Incorrect |
|---|---|---|
| Clickable action | `<button>` | `<div onClick>` |
| Navigation links | `<nav>`, `<a>` | `<div onClick>` |
| Page structure | `<main>`, `<header>`, `<footer>`, `<section>`, `<aside>` | nested `<div>`s |
| Form wrapper | `<form onSubmit>` | `<div>` with a click handler on a button |
| Field label | `<label htmlFor="...">` | text adjacent to an input |
| Data table | `<table>`, `<thead>`, `<tbody>`, `<tr>`, `<th>`, `<td>` | `<div>` grid layout |

---

## Responsive Layout

All layouts explicitly define behaviour at mobile, tablet, and desktop breakpoints using Tailwind's mobile-first prefixes. Desktop-only layouts are not acceptable:

```tsx
// Correct — mobile-first with responsive overrides
<div className="flex flex-col gap-4 sm:flex-row sm:gap-6 lg:gap-8">
  <aside className="w-full sm:w-64">...</aside>
  <main className="flex-1">...</main>
</div>

// Incorrect — layout only defined for desktop, unknown on mobile
<div className="flex gap-8">
  <aside className="w-64">...</aside>
  <main className="flex-1">...</main>
</div>
```

Breakpoints:
- Unprefixed: all screen sizes (mobile-first base)
- `sm:`: 640px and up (tablet)
- `md:`: 768px and up
- `lg:`: 1024px and up (desktop)
