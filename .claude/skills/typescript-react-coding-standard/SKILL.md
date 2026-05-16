---
name: typescript-react-coding-standard
description: TypeScript/React coding standard for frontend implementation. Load when writing any frontend TypeScript or TSX file — naming conventions, type discipline, component structure, and module organisation rules.
user-invocable: false
---

## Purpose

This skill defines the TypeScript and React coding conventions applied to every file in the frontend codebase. Apply these rules consistently across all `.ts` and `.tsx` files.

---

## Naming Conventions

| Construct | Convention | Examples |
|---|---|---|
| Components and component files | `PascalCase` | `Button.tsx`, `TransactionList.tsx` |
| Hooks | `camelCase` with `use` prefix | `useAuth.ts`, `useTransactions.ts` |
| Utilities, variables, functions | `camelCase` | `formatCurrency`, `parseDateRange` |
| Non-component files | `kebab-case` | `api-client.ts`, `format-currency.ts` |
| Constants | `SCREAMING_SNAKE_CASE` | `MAX_PAGE_SIZE`, `DEFAULT_CURRENCY` |
| Interfaces | `PascalCase` | `UserProfile`, `TransactionFilters` |

---

## Component Props

All component props are typed as an explicit `interface`, named `<ComponentName>Props`. Never inline props or use a `type` alias:

```ts
// Correct
interface TransactionCardProps {
  id: string;
  amount: number;
  description: string;
  onDelete: (id: string) => void;
}

const TransactionCard = ({ id, amount, description, onDelete }: TransactionCardProps) => {
  // ...
};

// Incorrect — inlined union type, not interface
const TransactionCard = ({ id }: { id: string }) => { ... };
```

---

## Type Discipline

- No `any` — use `unknown` with narrowing if the type is genuinely not known at write time
- All function parameters and return types are explicitly annotated
- Never duplicate a type that can be derived — if a Zod schema exists, use `z.infer<typeof Schema>` instead of a separate interface
- Exported types are declared in the same file as the code that owns them; not in a central `types/` directory

```ts
// Correct — derive from Zod schema
const LoginSchema = z.object({ email: z.string().email(), password: z.string().min(8) });
type LoginFormData = z.infer<typeof LoginSchema>;

// Incorrect — manual duplicate
interface LoginFormData { email: string; password: string; }
```

---

## Variable Declarations

- `const` for all component and function declarations — never `function` declarations in module scope
- `const` by default; `let` only when reassignment is required; never `var`

```ts
// Correct
const UserAvatar = ({ name }: UserAvatarProps) => { ... };
const formatCurrency = (amount: number): string => { ... };

// Incorrect
function UserAvatar(...) { ... }
var isLoading = true;
```

---

## Styling

- All styling is applied via Tailwind utility classes — no inline `style` props, no CSS modules, no `styled-components`
- Conditional classes use the `cn()` utility (see `tailwind-css` skill)

```tsx
// Correct
<button className={cn('px-4 py-2 rounded', isDisabled && 'opacity-50 cursor-not-allowed')}>
  Submit
</button>

// Incorrect
<button style={{ padding: '8px 16px', opacity: isDisabled ? 0.5 : 1 }}>
  Submit
</button>
```

---

## DOM Access

- Direct DOM manipulation (`document.querySelector`, `element.style`, `element.classList`) is forbidden
- `useRef` is the only accepted pattern for accessing DOM nodes, and only for focus management, scroll, or measuring dimensions
- Never read or write DOM properties directly from event handlers when React state can handle it instead

---

## Hooks Rules

- Hooks are called only at the top level of a function component or custom hook
- Hooks are never called inside conditions, loops, or nested functions
- The ESLint `react-hooks/rules-of-hooks` rule is the authoritative enforcer — never disable it

---

## Unused Code

- No unused imports — remove them immediately; do not comment them out
- No unused variables or parameters — prefix an intentionally unused parameter with `_` (`_event`)
- No dead code blocks, commented-out code, or TODO stubs unless the design explicitly specifies one

---

## Module Organisation

- Each `components/` subdirectory exposes its public surface via a barrel `index.ts`:

```
src/components/
  ui/
    Button.tsx
    Input.tsx
    index.ts      ← export { Button } from './Button'; export { Input } from './Input';
  transactions/
    TransactionCard.tsx
    TransactionList.tsx
    index.ts
```

- Import from the barrel, not the file directly, when consuming from outside the subdirectory:

```ts
// Correct
import { Button, Input } from '../components/ui';

// Incorrect (from outside the ui/ directory)
import { Button } from '../components/ui/Button';
```
