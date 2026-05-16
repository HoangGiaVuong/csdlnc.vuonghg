---
name: react-component-best-practices
description: React component design principles for frontend implementation. Load when writing any component — functional-only, container/presentational split, prop contracts, and list rendering rules.
user-invocable: false
---

## Purpose

This skill defines the component design rules applied to every React component in the frontend. Apply these rules regardless of the layer being implemented (types, state, or UI).

---

## Functional Components Only

All components are written as arrow function constants — no class components:

```tsx
// Correct
const UserAvatar = ({ name }: UserAvatarProps) => {
  return <div className="...">{name}</div>;
};

// Incorrect
class UserAvatar extends React.Component<UserAvatarProps> {
  render() { return <div>{this.props.name}</div>; }
}
```

---

## Single Responsibility

One component does one thing. If a component renders two unrelated concerns (e.g., a data table and a form modal), split it into two components.

The test: if you cannot describe a component's purpose in one noun phrase without using "and", it should be split.

---

## Container / Presentational Split

This split is **mandatory** — not a suggestion. Every feature is implemented as a pair:

**Container component** (e.g. `TransactionListContainer`):
- Owns `useState` for data state (loading, error, items)
- Calls `useEffect` for data fetching
- Calls service or API functions
- Passes data and callbacks down as props to the presentational component
- Contains no JSX beyond the presentational component it renders

**Presentational component** (e.g. `TransactionList`):
- Receives all data via props
- Contains no `useEffect`, no API calls, no direct data fetching
- Contains all the JSX and layout
- Is fully testable without a network or API

```tsx
// Container
const TransactionListContainer = () => {
  const [transactions, setTransactions] = useState<Transaction[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    transactionService.getAll()
      .then(setTransactions)
      .catch((err) => setError(err.message))
      .finally(() => setIsLoading(false));
  }, []);

  return <TransactionList transactions={transactions} isLoading={isLoading} error={error} />;
};

// Presentational
interface TransactionListProps {
  transactions: Transaction[];
  isLoading: boolean;
  error: string | null;
}

const TransactionList = ({ transactions, isLoading, error }: TransactionListProps) => {
  if (isLoading) return <LoadingSpinner />;
  if (error) return <ErrorMessage message={error} />;
  return (
    <ul>
      {transactions.map((t) => (
        <TransactionCard key={t.id} {...t} />
      ))}
    </ul>
  );
};
```

---

## Prop Drilling Limit

Props may be passed through **at most two levels** of intermediary components. If a value must travel deeper, one of these applies:
- Lift state to a React context (see `react-context` skill)
- Co-locate the consuming component closer to the state source

---

## Controlled Inputs

All form inputs are controlled: every `<input>`, `<select>`, and `<textarea>` has both a `value` prop and an `onChange` handler. Uncontrolled inputs (`defaultValue`, unmanaged refs) are not used:

```tsx
// Correct — controlled
const [email, setEmail] = useState('');
<input value={email} onChange={(e) => setEmail(e.target.value)} />

// Incorrect — uncontrolled
<input defaultValue="user@example.com" />
```

---

## List Rendering and Keys

Every list item rendered with `.map()` must have a `key` prop that is:
- **Stable**: the same item always gets the same key across renders
- **Unique**: no two items in the same list share a key
- **From the data**: typically the item's database `id` field

Array index as a key is only acceptable when the list is static (never reordered, never filtered, items never inserted or removed). For any dynamic list, always use the item's unique identifier:

```tsx
// Correct
{transactions.map((t) => (
  <TransactionCard key={t.id} transaction={t} />
))}

// Incorrect — index key on a dynamic list
{transactions.map((t, index) => (
  <TransactionCard key={index} transaction={t} />
))}
```

---

## Memoization

`React.memo`, `useMemo`, and `useCallback` are applied **only** where a measured render cost justifies them. They are never applied speculatively as a "default good practice":

- Do not wrap every component in `React.memo`
- Do not wrap every function in `useCallback`
- Do not wrap every computed value in `useMemo`

Profile first. Memoize only the component or value where profiling shows a real performance problem.
