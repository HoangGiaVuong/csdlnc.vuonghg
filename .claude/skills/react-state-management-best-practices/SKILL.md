---
name: react-state-management-best-practices
description: React state placement rules for frontend implementation. Load when writing any component that owns or reads state — co-location principle, context usage boundaries, and derived state rules.
user-invocable: false
---

## Purpose

This skill defines where state lives and how it flows in the frontend. Apply these rules whenever you are deciding where to put `useState`, whether to introduce context, or how to compute derived values.

---

## State Placement Decision

Use this flow to decide where a piece of state belongs:

```
Is the state used by exactly one component?
  YES → useState in that component (local state)
  NO  → Is it used by two sibling components or a small subtree?
          YES → Lift to their closest common ancestor
          NO  → Is it slow-changing and consumed by many unrelated components?
                  YES → React context
                  NO  → Lift to the closest common ancestor and pass as props
```

---

## Local State (`useState`)

Use `useState` for concerns that are:
- Scoped to a single component
- UI-only (not persisted, not shared): modal open/closed, input focus, active tab, loading indicator state

```tsx
// Correct — UI-only, scoped to one component
const [isModalOpen, setIsModalOpen] = useState(false);
const [activeTab, setActiveTab] = useState<'income' | 'expense'>('income');
```

Do not lift UI state higher than the component that uses it. A modal's open state belongs in the component that controls that modal, not in a parent.

---

## Context

Use React context for state that is:
- Read by many components that are not in a direct parent-child chain
- Slow-changing: auth state, current user, theme, locale

Do **not** use context for:
- High-frequency updates: cursor position, scroll offset, per-keystroke input values — these cause all consumers to re-render on every change
- State that only two or three components share — lift to a common ancestor instead

Context is not a global state store. It is a broadcasting mechanism for values that are stable enough that every consumer re-rendering on change is acceptable.

---

## State Co-location

State lives as close as possible to where it is used. Do not lift state higher than the lowest common ancestor of its consumers.

```
INCORRECT — unnecessarily lifted:
  <App>           ← owns filterText state
    <Header />    ← doesn't need it
    <Sidebar />   ← doesn't need it
    <TransactionList filterText={...} />   ← only consumer

CORRECT — co-located:
  <App>
    <Header />
    <Sidebar />
    <TransactionListContainer />   ← owns filterText state
      <FilterInput ... />
      <TransactionList ... />
```

---

## Derived State

Values that can be computed from existing state are **not** stored as separate `useState` entries. Compute them in render or in a `useMemo`:

```tsx
// Incorrect — derived value stored as state that must be kept in sync
const [transactions, setTransactions] = useState<Transaction[]>([]);
const [total, setTotal] = useState(0);  // ← always recalculated from transactions anyway

useEffect(() => {
  setTotal(transactions.reduce((sum, t) => sum + t.amount, 0));
}, [transactions]);

// Correct — derived in render
const [transactions, setTransactions] = useState<Transaction[]>([]);
const total = transactions.reduce((sum, t) => sum + t.amount, 0);  // computed directly

// Correct — derived with useMemo when expensive
const total = useMemo(
  () => transactions.reduce((sum, t) => sum + t.amount, 0),
  [transactions]
);
```

The rule: if a value can be computed from props or other state, never store it in `useState`. A `useState` that is always updated inside a `useEffect` watching another `useState` is a derived-state anti-pattern.
