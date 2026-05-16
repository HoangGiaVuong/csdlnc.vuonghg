---
name: react-context
description: React Context API reference for frontend implementation. Load when writing auth context, user context, or any shared state provider — createContext, provider structure, useContext consumption, and context splitting.
user-invocable: false
---

## Purpose

This skill covers the React Context API used for cross-cutting state (auth, current user, theme). Apply these patterns when writing context files, provider components, and the custom hooks that consume them.

---

## `createContext`

```ts
import { createContext } from 'react';

// Always provide an explicit type. Use null as default when the provider is required.
const AuthContext = createContext<AuthContextType | null>(null);
```

**TypeScript typing:**
- Always pass an explicit generic: `createContext<T>(defaultValue)`
- For contexts that are only meaningful inside a provider, use `null` as the default value and add a null-guard in the consuming hook (see below)
- Never use `{}` or `undefined` as a default if the context type is an object — use `null` so the guard can detect "not inside a provider"

---

## Provider Component Structure

The provider component owns the shared state and passes it to all descendants:

```tsx
import { createContext, useCallback, useMemo, useState } from 'react';

interface AuthContextType {
  currentUser: User | null;
  login: (credentials: LoginCredentials) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextType | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [currentUser, setCurrentUser] = useState<User | null>(null);

  const login = useCallback(async (credentials: LoginCredentials) => {
    const user = await authService.login(credentials);
    setCurrentUser(user);
  }, []);

  const logout = useCallback(() => {
    setCurrentUser(null);
  }, []);

  // Memoize the value object — prevents all consumers from re-rendering
  // every time the AuthProvider's parent re-renders
  const value = useMemo<AuthContextType>(
    () => ({ currentUser, login, logout }),
    [currentUser, login, logout]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
```

**Key points:**
- The provider component owns the state — not the context object itself
- Wrap the value object in `useMemo` and each function in `useCallback` to stabilise references
- Without memoization, every parent re-render creates a new value object and causes all consumers to re-render

---

## Custom Hook with Null Guard

Never call `useContext` directly in consumer components. Wrap it in a custom hook that:
1. Applies the null guard (throws a clear error if used outside the provider)
2. Returns a non-nullable type, so callers don't need null checks

```ts
import { useContext } from 'react';

export function useAuth(): AuthContextType {
  const ctx = useContext(AuthContext);
  if (ctx === null) {
    throw new Error('useAuth must be used within an <AuthProvider>');
  }
  return ctx;
}
```

Usage in components:

```tsx
const Dashboard = () => {
  const { currentUser, logout } = useAuth();  // always non-null here

  return (
    <div>
      <p>Hello, {currentUser?.name}</p>
      <button onClick={logout}>Log out</button>
    </div>
  );
};
```

---

## Split Contexts by Concern

Do not create one global "app context" that holds everything. Each concern gets its own context:

```
// Correct — separate contexts
AuthContext         → currentUser, login, logout
ThemeContext        → theme, setTheme
NotificationContext → notifications, addNotification, dismissNotification

// Incorrect — one blob
AppContext → { currentUser, login, logout, theme, setTheme, notifications, ... }
```

Splitting contexts:
- Prevents unrelated components from re-rendering when unrelated state changes
- Makes the dependency of each component explicit
- Keeps provider files small and focused

---

## Re-render Implications

Any component that calls `useContext(SomeContext)` re-renders whenever the context value changes. This means:
- Keep context values focused — do not include rapidly-changing values (input state, scroll position, cursor coordinates)
- Memoize the value object in the provider (shown above) so reference equality is preserved between renders when the data has not actually changed
- If a context contains both fast-changing and slow-changing values, split them into separate contexts

---

## File Organisation

Each context lives in its own file under `src/contexts/`:

```
src/
  contexts/
    auth.tsx        ← AuthContext, AuthProvider, useAuth
    theme.tsx       ← ThemeContext, ThemeProvider, useTheme
  main.tsx          ← wrap app with providers
```

Export from the context file: the provider component and the custom hook. Do not export the raw context object — consumers always go through the custom hook.
