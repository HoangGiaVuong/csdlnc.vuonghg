---
name: react-router
description: React Router v6 reference for frontend implementation. Load when writing routing setup, navigation, or protected routes — BrowserRouter, Routes, Route, navigation hooks, and the protected route wrapper pattern.
user-invocable: false
---

## Purpose

This skill covers React Router **v6** APIs used in the frontend. Apply these patterns when setting up the route tree, writing navigation logic, and implementing protected routes. All patterns are v6 — do not use v5 APIs (`Switch`, `exact`, `useHistory`, `<Redirect>`, `component=` prop).

---

## App Root Setup

Wrap the app in `BrowserRouter` at the entry point:

```tsx
// main.tsx
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import App from './App';

createRoot(document.getElementById('root')!).render(
  <BrowserRouter>
    <App />
  </BrowserRouter>
);
```

---

## `Routes` and `Route`

Use `Routes` + `Route` in v6. Key differences from v5:
- No `<Switch>` — `<Routes>` replaces it (best-match wins automatically)
- No `exact` prop — all paths match exactly by default
- `element` prop takes JSX, not a component reference
- Nested routes render their element in the parent's `<Outlet>`

```tsx
// App.tsx
import { Routes, Route } from 'react-router-dom';

export default function App() {
  return (
    <Routes>
      {/* Layout route — renders shared UI, exposes <Outlet> for children */}
      <Route path="/" element={<Layout />}>
        <Route index element={<Home />} />              {/* matches "/" exactly */}
        <Route path="about" element={<About />} />
        <Route path="users/:userId" element={<UserProfile />} />

        {/* Protected subtree — no path, invisible in URL */}
        <Route element={<ProtectedRoute />}>
          <Route path="dashboard" element={<Dashboard />} />
          <Route path="settings" element={<Settings />} />
        </Route>

        <Route path="*" element={<NotFound />} />       {/* catch-all 404 */}
      </Route>
    </Routes>
  );
}
```

---

## `Outlet`

`<Outlet>` is a placeholder in a parent route's component where the matched child route renders:

```tsx
// Layout.tsx
import { Outlet } from 'react-router-dom';

export default function Layout() {
  return (
    <div>
      <header><NavBar /></header>
      <main>
        <Outlet />  {/* matched child route renders here */}
      </main>
    </div>
  );
}
```

---

## `useNavigate`

Programmatic navigation. Returns a stable `navigate` function:

```ts
import { useNavigate } from 'react-router-dom';

function LoginForm() {
  const navigate = useNavigate();

  const handleSubmit = async () => {
    await login(credentials);

    navigate('/dashboard');                          // push new history entry
    navigate('/dashboard', { replace: true });       // replace current entry (no Back button)
    navigate('/dashboard', { state: { from: '/login' } }); // attach state
    navigate(-1);                                    // go back (like browser Back)
  };
}
```

---

## `useParams`

Typed extraction of dynamic path segments. Parameters are always `string | undefined` — always narrow:

```tsx
import { useParams } from 'react-router-dom';

// Route: <Route path="users/:userId" element={<UserProfile />} />
function UserProfile() {
  const { userId } = useParams<'userId'>();

  if (!userId) return <NotFound />;

  return <div>User: {userId}</div>;
}
```

---

## `useLocation`

Access the current location object, including `pathname`, `search`, `hash`, and navigation `state`:

```ts
import { useLocation } from 'react-router-dom';

interface LocationState {
  from: string;
}

function LoginPage() {
  const location = useLocation();
  const state = location.state as LocationState | null;
  const from = state?.from ?? '/dashboard';

  // After login, redirect back to the original destination
  const handleLogin = async () => {
    await login();
    navigate(from, { replace: true });
  };
}
```

`state` is untyped at runtime — always cast with `as YourType | null` and use optional chaining.

---

## `Navigate` Component

Declarative redirect — renders nothing and immediately navigates:

```tsx
import { Navigate } from 'react-router-dom';

// Simple redirect
<Route path="/old-page" element={<Navigate to="/new-page" replace />} />

// Conditional redirect in component render
if (!isAuthenticated) {
  return <Navigate to="/login" replace state={{ from: location.pathname }} />;
}
```

---

## Protected Route Pattern

A layout route (no `path`) that checks authentication and either renders `<Outlet>` for its children or redirects to login. This is the canonical pattern — implement it exactly:

```tsx
// src/components/ProtectedRoute.tsx
import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { useAuth } from '../hooks/useAuth';

export default function ProtectedRoute() {
  const { isAuthenticated } = useAuth();
  const location = useLocation();

  if (!isAuthenticated) {
    return (
      <Navigate
        to="/login"
        replace
        state={{ from: location.pathname }}
      />
    );
  }

  return <Outlet />;
}
```

Wire it into the route tree as a layout route (no `path`):

```tsx
<Route element={<ProtectedRoute />}>
  <Route path="dashboard" element={<Dashboard />} />
  <Route path="settings" element={<Settings />} />
</Route>
```

In the login page, read back the original destination from location state:

```tsx
// src/pages/Login.tsx
import { useLocation, useNavigate } from 'react-router-dom';

interface LocationState { from: string; }

function Login() {
  const navigate = useNavigate();
  const location = useLocation();
  const state = location.state as LocationState | null;
  const from = state?.from ?? '/dashboard';

  const handleLogin = async () => {
    await performLogin();
    navigate(from, { replace: true });
  };
}
```

---

## v5 → v6 Quick Reference

| v5 | v6 |
|---|---|
| `<Switch>` | `<Routes>` |
| `exact` prop | Default behaviour (all paths exact) |
| `component={Foo}` | `element={<Foo />}` |
| `<Redirect to="...">` | `<Navigate to="...">` |
| `useHistory().push()` | `useNavigate()` |
| Nested `<Route>` in child JSX | `<Outlet>` in parent + child `<Route>` entries |
