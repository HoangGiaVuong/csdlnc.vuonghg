---
name: tailwind-css
description: Tailwind CSS reference for frontend implementation. Load when writing any component with styling — utility class composition, responsive prefixes, state variants, conditional classes with clsx/cn, and dark mode.
user-invocable: false
---

## Purpose

This skill covers the Tailwind CSS v3 utility patterns, responsive prefixes, state variants, and the `cn()` helper used throughout the frontend. Apply these patterns when writing any component that has a `className` prop.

---

## Utility Class Composition

All styling is applied via Tailwind utility classes directly on elements. Do not use `@apply` in component files, CSS modules, or inline `style` props:

```tsx
// Correct — utilities directly on element
<button className="inline-flex items-center px-4 py-2 rounded-md font-medium bg-blue-600 text-white hover:bg-blue-700">
  Save
</button>

// Incorrect — @apply in CSS
// .btn { @apply px-4 py-2 rounded-md; }  ← do not do this in component files
```

When the same combination of 5+ utilities appears on multiple elements, extract them into a shared **component** — not into a `@apply` directive.

---

## Responsive Prefixes

Tailwind is **mobile-first**: unprefixed utilities apply at all screen sizes; prefixed utilities apply at that breakpoint and above (min-width):

| Prefix | Min-width |
|---|---|
| (none) | All sizes — mobile base |
| `sm:` | 640px |
| `md:` | 768px |
| `lg:` | 1024px |
| `xl:` | 1280px |
| `2xl:` | 1536px |

```
// Layout: stacked on mobile, side-by-side on tablet and up
"flex flex-col gap-4 md:flex-row md:gap-6"

// Grid: 1 col mobile, 2 cols tablet, 4 cols desktop
"grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4"

// Width: full on mobile, half on tablet, third on desktop
"w-full md:w-1/2 lg:w-1/3"

// Show/hide at breakpoints
"hidden md:block"     // hidden on mobile, visible md and up
"block md:hidden"     // visible on mobile, hidden md and up

// Text size scaling
"text-sm md:text-base lg:text-lg"

// Padding scaling
"px-4 md:px-8 xl:px-16"
```

**Rule:** Never use `sm:` for mobile-only styles. Unprefixed = mobile. Prefixed = override upward.

---

## State Variants

State variants modify a utility when a condition is true. Stack multiple variants left-to-right:

**Interactive:**

```
"hover:bg-blue-700"
"focus:outline-none focus:ring-2 focus:ring-blue-500 focus:ring-offset-2"
"focus-visible:ring-2 focus-visible:ring-blue-500 focus-visible:ring-offset-2"
"active:scale-95"
```

**Form state:**

```
"disabled:opacity-50 disabled:cursor-not-allowed"
"invalid:border-red-500"
"placeholder:text-gray-400 placeholder:italic"
```

**ARIA:**

```
"aria-checked:bg-sky-700"
"aria-expanded:rotate-180"
"aria-disabled:opacity-50"
```

**Group** — style a child based on parent state. Parent gets `group`; children use `group-{variant}:`:

```tsx
<a className="group flex items-center gap-2 p-4 hover:bg-gray-50">
  <span className="text-gray-700 group-hover:text-blue-600">Link text</span>
  <svg className="opacity-0 group-hover:opacity-100 transition-opacity" />
</a>
```

**Peer** — style an element based on a **sibling's** state. Sibling gets `peer`; target uses `peer-{variant}:`. The peer must come before the target in the DOM:

```tsx
<input className="peer border rounded px-3 py-2 invalid:border-red-500" />
<p className="hidden peer-invalid:block text-sm text-red-600">
  Please enter a valid email.
</p>
```

**Stacking variants:**

```
"dark:hover:bg-gray-700"          // dark mode + hover
"md:group-hover:translate-x-1"   // md breakpoint + group hover
"disabled:hover:bg-gray-100"     // disabled AND hovered
```

---

## `cn()` — Conditional Classes

The `cn()` utility combines `clsx` (conditional logic) with `tailwind-merge` (conflict resolution). It lives in `src/lib/utils.ts`:

```ts
// src/lib/utils.ts
import { clsx, type ClassValue } from 'clsx';
import { twMerge } from 'tailwind-merge';

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}
```

**Why both?**
- `clsx` handles conditional logic (falsy values are ignored)
- `twMerge` resolves conflicting Tailwind utilities so the last one wins — without it, `"bg-blue-500 bg-red-500"` would leave both classes in the output

**Usage patterns:**

```tsx
import { cn } from '../lib/utils';

// String (always applied)
cn('px-4 py-2 rounded')

// Conditional (falsy values are dropped)
cn('px-4', isLarge && 'px-8', isDisabled && 'opacity-50')

// Object syntax (key = class, value = condition)
cn({ 'bg-blue-600 text-white': isPrimary, 'bg-gray-100': !isPrimary })

// Mixed
cn(
  'inline-flex items-center px-4 py-2 rounded-md font-medium transition-colors',
  'focus-visible:ring-2 focus-visible:ring-blue-500 focus-visible:ring-offset-2',
  {
    'bg-blue-600 text-white hover:bg-blue-700': variant === 'primary',
    'bg-gray-100 text-gray-800 hover:bg-gray-200': variant === 'secondary',
    'opacity-50 cursor-not-allowed pointer-events-none': isDisabled,
  },
  className  // caller-supplied classes always go last — they override base styles
)
```

**Conflict resolution example:**

```ts
// Without tailwind-merge — both bg classes present, unpredictable
clsx('px-4 bg-blue-500', 'bg-red-500')  // → "px-4 bg-blue-500 bg-red-500"

// With cn() — last class in conflicting group wins
cn('px-4 bg-blue-500', 'bg-red-500')    // → "px-4 bg-red-500"
```

---

## Dark Mode

Use the `dark:` prefix with class-based dark mode (configured via `darkMode: 'class'` in `tailwind.config.js`). The `dark` class is applied to `<html>`:

```tsx
// Light/dark background pair
"bg-white dark:bg-gray-900"

// Text
"text-gray-900 dark:text-white"
"text-gray-500 dark:text-gray-400"

// Border
"border-gray-200 dark:border-gray-700"

// Combined with hover
"hover:bg-gray-100 dark:hover:bg-gray-800"

// Combined with group
"group-hover:text-gray-900 dark:group-hover:text-white"
```

Toggle dark mode by adding/removing the `dark` class on `document.documentElement`.

---

## Shared Component Extraction

When the same utility combination appears on 3+ elements across the codebase, extract it into a shared component — not a CSS `@apply` block:

```tsx
// Correct — extract into a reusable component
const Badge = ({ children, variant }: BadgeProps) => (
  <span className={cn(
    'inline-flex items-center px-2 py-0.5 rounded text-xs font-medium',
    { 'bg-green-100 text-green-800': variant === 'success' },
    { 'bg-red-100 text-red-800': variant === 'error' }
  )}>
    {children}
  </span>
);

// Incorrect — @apply in CSS file
// .badge { @apply inline-flex items-center px-2 py-0.5 rounded text-xs font-medium; }
```
