/**
 * ProtectedRoute — layout route that guards protected pages (HLD §7.3).
 *
 * While auth is not yet initialised (localStorage restore in-flight) → themed loading state.
 * Unauthenticated → redirect to /login, preserving the intended path in location state.
 * Authenticated → render <Outlet /> for nested routes.
 */

import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { useAuth } from '../contexts/auth';

const ProtectedRoute = () => {
  const { isAuthenticated, isInitialised } = useAuth();
  const location = useLocation();

  if (!isInitialised) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-950">
        <div className="flex flex-col items-center gap-4">
          <div className="h-10 w-10 animate-spin rounded-full border-4 border-slate-700 border-t-indigo-500" />
          <p className="text-sm text-slate-400">Loading…</p>
        </div>
      </div>
    );
  }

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
};

export default ProtectedRoute;
