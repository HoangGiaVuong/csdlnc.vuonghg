/**
 * NotFound — 404 fallback page (HLD §7.2 catch-all *).
 * Public route — no auth required.
 */

import { Link } from 'react-router-dom';

const NotFound = () => {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-slate-950 px-4">
      <div className="rounded-lg bg-slate-900 border border-slate-700 p-8 shadow-md text-center max-w-md w-full">
        <h1 className="text-2xl font-semibold text-slate-100 mb-2">404 — Page Not Found</h1>
        <p className="text-sm text-slate-400 mb-6">
          The page you are looking for does not exist.
        </p>
        <Link
          to="/movies"
          className="inline-block rounded-lg bg-indigo-500 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-600 focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-900 transition-colors"
        >
          Back to Catalogue
        </Link>
      </div>
    </div>
  );
};

export default NotFound;
