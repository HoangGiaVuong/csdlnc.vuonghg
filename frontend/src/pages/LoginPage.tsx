/**
 * LoginPage — placeholder (Stage 7 will implement the auth form).
 * Public route. HLD §7.2, §7.7.
 */

import { Link } from 'react-router-dom';

const LoginPage = () => {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-slate-950 px-4">
      <div className="rounded-lg bg-slate-900 border border-slate-700 p-8 shadow-md text-center max-w-md w-full">
        <h1 className="text-2xl font-semibold text-slate-100 mb-2">Login</h1>
        <p className="text-sm text-slate-400 mb-6">Auth form — coming in Stage 7.</p>
        <Link
          to="/register"
          className="text-sm text-indigo-400 hover:text-indigo-300 focus-visible:ring-2 focus-visible:ring-indigo-500 rounded"
        >
          No account? Register
        </Link>
      </div>
    </div>
  );
};

export default LoginPage;
