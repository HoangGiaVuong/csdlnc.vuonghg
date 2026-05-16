---
name: react
description: React hooks API reference for frontend implementation. Load when writing hooks, effects, or custom hooks — useState, useEffect, useContext, useRef, useMemo, useCallback, useReducer, and custom hook extraction.
user-invocable: false
---

## Purpose

This skill covers the React hooks API used in the frontend. Apply these patterns when writing components, custom hooks, and any code that manages state or side effects.

---

## `useState`

```ts
function useState<S>(initialState: S | (() => S)): [S, Dispatch<SetStateAction<S>>]
```

**Typed initialisation:**

```ts
// Inferred — TypeScript infers from the initial value
const [isOpen, setIsOpen] = useState(false);

// Explicit generic — required for union types and empty arrays
const [status, setStatus] = useState<'idle' | 'loading' | 'done'>('idle');
const [items, setItems]   = useState<Transaction[]>([]);
const [user, setUser]     = useState<User | null>(null);
```

**Functional updater** — required when queuing multiple updates or when the new value depends on the previous:

```ts
// Correct — functional updater
setCount(prev => prev + 1);
setItems(prev => [...prev, newItem]);
setForm(prev => ({ ...prev, email: value }));

// Incorrect — may use a stale snapshot when multiple updates are batched
setCount(count + 1);
```

**Lazy initialiser** — pass a function, not a call, to avoid running expensive logic on every render:

```ts
// Correct — createInitialState() runs once
const [state, setState] = useState(() => createInitialState());

// Incorrect — createInitialState() runs on every render
const [state, setState] = useState(createInitialState());
```

**Key rules:**
- The setter (`setX`) identity is stable — safe to omit from `useEffect` dependency arrays
- Changing state does not update the current-render snapshot — the new value is visible on the next render
- Mutating an object in place without replacing it will not trigger a re-render (`Object.is` comparison)

---

## `useEffect`

```ts
function useEffect(effect: () => void | (() => void), deps?: readonly unknown[]): void
```

**Dependency array behaviour:**

| `deps` argument | When effect runs |
|---|---|
| `[dep1, dep2]` | After mount, and after any render where a dep changed |
| `[]` | After the initial mount only |
| omitted | After every render |

**Cleanup pattern** — always clean up subscriptions, timers, and connections:

```ts
useEffect(() => {
  const id = setInterval(() => setNow(Date.now()), 1000);
  return () => clearInterval(id);
}, []);

useEffect(() => {
  window.addEventListener('resize', handleResize);
  return () => window.removeEventListener('resize', handleResize);
}, []);
```

**Fetch on mount with AbortController** (prevents stale-response state updates):

```ts
useEffect(() => {
  const controller = new AbortController();

  const fetchData = async () => {
    try {
      const res = await apiClient.get<ApiEnvelope<User[]>>('/users', {
        signal: controller.signal,
      });
      setUsers(res.data.data);
    } catch (err) {
      if (axios.isCancel(err)) return;
      setError(err as ApiRequestError);
    } finally {
      setIsLoading(false);
    }
  };

  fetchData();
  return () => controller.abort();
}, []);
```

**Key rules:**
- Never omit deps to suppress a lint warning — fix the underlying issue instead
- `useEffect` is not for derived state — compute derived values directly in render
- Objects and functions created during render are unstable — move them inside the effect, or stabilise with `useMemo`/`useCallback`

---

## `useContext`

```ts
function useContext<T>(context: Context<T>): T
```

Always consume context through a custom hook, not directly. The custom hook adds a null guard (see `react-context` skill for the full provider/hook pattern):

```ts
const { currentUser } = useAuth();  // custom hook wrapping useContext
```

The calling component must be inside the corresponding provider tree.

---

## `useRef`

```ts
// DOM ref — use when attaching to an element
function useRef<T>(initialValue: T | null): RefObject<T>

// Mutable value ref — use for instance variables
function useRef<T>(initialValue: T): MutableRefObject<T>
```

**DOM ref** — for focus management, scroll, and measuring dimensions:

```ts
const inputRef = useRef<HTMLInputElement>(null);

// In an event handler or effect — always null-check
inputRef.current?.focus();
```

**Mutable instance variable** — for values that must persist across renders but do not trigger re-renders (timer IDs, previous values):

```ts
const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

const handleStart = () => {
  timerRef.current = setTimeout(callback, 1000);
};

const handleStop = () => {
  if (timerRef.current) clearTimeout(timerRef.current);
};
```

**Key rules:**
- Changing `ref.current` does not trigger a re-render — use `useState` if the value must be displayed
- Never read or write `ref.current` during render — only in event handlers or effects

---

## `useMemo`

```ts
function useMemo<T>(calculateValue: () => T, deps: readonly unknown[]): T
```

Use for expensive computations or to stabilise object/array references passed as props or used as effect dependencies:

```ts
// Expensive filtered list
const visibleTransactions = useMemo(
  () => transactions.filter(t => t.type === activeTab),
  [transactions, activeTab]
);

// Stable object reference as an effect dependency
const queryParams = useMemo(
  () => ({ page, pageSize, sortBy }),
  [page, pageSize, sortBy]
);
```

**When to use:**
- The calculation is demonstrably slow (profiling shows > ~1 ms)
- The result is passed as a prop to a `memo()`-wrapped child
- The result is a dependency of another hook

**Never** apply speculatively — see `react-component-best-practices` skill.

---

## `useCallback`

```ts
function useCallback<T extends (...args: any[]) => any>(callback: T, deps: readonly unknown[]): T
```

Returns the same function reference as long as deps have not changed. Use to stabilise callbacks passed to `memo()`-wrapped children or listed as effect dependencies:

```ts
const handleDelete = useCallback((id: string) => {
  setItems(prev => prev.filter(item => item.id !== id));
}, []); // functional updater — no items dependency needed

// Child only re-renders when handleDelete reference changes
return <TransactionList onDelete={handleDelete} />;
```

**Key rules:**
- `useState` setters and `useReducer` dispatch are always stable — omit them from deps
- Only use when the callee cares about reference equality; otherwise it adds overhead without benefit

---

## `useReducer`

```ts
function useReducer<S, A>(
  reducer: (state: S, action: A) => S,
  initialState: S
): [S, Dispatch<A>]
```

Use over `useState` when state has multiple related sub-values or the update logic involves complex conditions across several fields.

**Discriminated union actions** (canonical TypeScript pattern):

```ts
type TransactionAction =
  | { type: 'loaded'; transactions: Transaction[] }
  | { type: 'added';  transaction: Transaction }
  | { type: 'deleted'; id: string };

function transactionReducer(
  state: Transaction[],
  action: TransactionAction
): Transaction[] {
  switch (action.type) {
    case 'loaded':  return action.transactions;
    case 'added':   return [...state, action.transaction];
    case 'deleted': return state.filter(t => t.id !== action.id);
    default: {
      const _: never = action;  // exhaustiveness check
      throw new Error('Unknown action: ' + (_ as any).type);
    }
  }
}

const [transactions, dispatch] = useReducer(transactionReducer, []);

dispatch({ type: 'loaded', transactions: data });
dispatch({ type: 'deleted', id: '42' });
```

**Key rules:**
- The reducer must be pure — no side effects, no mutations
- `dispatch` identity is stable — safe to omit from `useEffect` dependency arrays

---

## Custom Hook Extraction

When a group of hooks is used in two or more components, extract it into a custom hook:

```ts
// src/hooks/useTransactions.ts
export function useTransactions() {
  const [transactions, setTransactions] = useState<Transaction[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();

    transactionService.getAll({ signal: controller.signal })
      .then(setTransactions)
      .catch((err) => {
        if (!axios.isCancel(err)) setError(err.message);
      })
      .finally(() => setIsLoading(false));

    return () => controller.abort();
  }, []);

  return { transactions, isLoading, error };
}

// Usage in a container component
const TransactionListContainer = () => {
  const { transactions, isLoading, error } = useTransactions();
  return <TransactionList transactions={transactions} isLoading={isLoading} error={error} />;
};
```

**Rules:**
- Custom hooks must start with `use` — enforced by the `react-hooks/rules-of-hooks` lint rule
- Custom hooks can call other hooks — the same hooks rules apply inside them
- Return only the values and functions callers need — do not return the full internal state
- Each custom hook has one responsibility; split if it grows to encompass two unrelated concerns
