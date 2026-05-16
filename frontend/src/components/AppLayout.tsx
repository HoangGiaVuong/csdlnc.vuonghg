/**
 * AppLayout — top nav + page outlet (HLD §7.4).
 *
 * Presentational: receives auth context via hook for Logout only.
 * Nav links: Catalogue → /movies, Recommendations → /recommendations, Ratings → /ratings.
 * Logout: calls auth.logout() then navigates to /login (client-side only, no API call).
 * Active-route indicator via NavLink className callback.
 */

import { NavLink, Outlet, useNavigate } from 'react-router-dom';
import { useAuth } from '../contexts/auth';
import { cn } from '../lib/utils';

interface NavItem {
  label: string;
  to: string;
}

const NAV_ITEMS: NavItem[] = [
  { label: 'Catalogue', to: '/movies' },
  { label: 'Recommendations', to: '/recommendations' },
  { label: 'Ratings', to: '/ratings' },
];

const AppLayout = () => {
  const { logout } = useAuth();
  const navigate = useNavigate();

  const handleLogout = (): void => {
    logout();
    navigate('/login', { replace: true });
  };

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="border-b border-slate-700 bg-slate-900 shadow-md">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3 sm:px-6 lg:px-8">
          <span className="text-lg font-semibold text-slate-100">
            MovieRec
          </span>

          <nav aria-label="Main navigation" className="flex items-center gap-1 sm:gap-2">
            {NAV_ITEMS.map(({ label, to }) => (
              <NavLink
                key={to}
                to={to}
                className={({ isActive }) =>
                  cn(
                    'rounded-md px-3 py-2 text-sm font-medium transition-colors',
                    'focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-900',
                    isActive
                      ? 'bg-indigo-500/10 text-indigo-400'
                      : 'text-slate-400 hover:bg-slate-800 hover:text-slate-100',
                  )
                }
              >
                {label}
              </NavLink>
            ))}

            <button
              onClick={handleLogout}
              className={cn(
                'rounded-md px-3 py-2 text-sm font-medium text-slate-400 transition-colors',
                'hover:bg-slate-800 hover:text-slate-100',
                'focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-900',
              )}
            >
              Logout
            </button>
          </nav>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6 lg:px-8">
        <Outlet />
      </main>
    </div>
  );
};

export default AppLayout;
