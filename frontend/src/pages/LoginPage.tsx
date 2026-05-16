/**
 * LoginPage — Stage 7 implementation (HLD §7.7, §7.1, §5, §4.1).
 *
 * Dark-themed centered card, single-column controlled form.
 * Validates on submit (required fields), shows inline field errors.
 * On success: stores tokens via AuthContext.login(), then navigates to the
 *   intended path preserved in location.state.from (§7.3) or /movies.
 * On 401 AUTHENTICATION_ERROR: form-level banner.
 * On 400 VALIDATION_ERROR: inline field errors when details present,
 *   otherwise form-level banner.
 * Post-register: when redirected from RegisterPage, shows a success notice.
 *
 * API: POST /api/v1/auth/login/
 * Request body: { username: string, password: string }
 * Success (200): { data: { access: string, refresh: string, userId: number } }
 */

import { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { ApiRequestError, apiClient } from '../api/client';
import { useAuth } from '../contexts/auth';
import { cn } from '../lib/utils';

// ─── Types ────────────────────────────────────────────────────────────────────

interface LoginFormFields {
  username: string;
  password: string;
}

interface LoginFieldErrors {
  username: string;
  password: string;
}

interface LoginSuccessData {
  access: string;
  refresh: string;
  userId: number;
}

interface LoginSuccessEnvelope {
  data: LoginSuccessData;
}

interface LoginLocationState {
  from?: string;
  registered?: boolean;
  username?: string;
}

// ─── Component ───────────────────────────────────────────────────────────────

const LoginPage = () => {
  const navigate = useNavigate();
  const location = useLocation();
  const { login } = useAuth();

  const locationState = location.state as LoginLocationState | null;
  const intendedPath = locationState?.from ?? '/movies';
  const justRegistered = locationState?.registered === true;
  const registeredUsername = locationState?.username ?? '';

  const [fields, setFields] = useState<LoginFormFields>({
    username: registeredUsername,
    password: '',
  });
  const [fieldErrors, setFieldErrors] = useState<LoginFieldErrors>({ username: '', password: '' });
  const [formError, setFormError] = useState<string>('');
  const [isSubmitting, setIsSubmitting] = useState(false);

  const validate = (): boolean => {
    const errors: LoginFieldErrors = { username: '', password: '' };
    let valid = true;

    if (!fields.username.trim()) {
      errors.username = 'Username is required.';
      valid = false;
    }
    if (!fields.password) {
      errors.password = 'Password is required.';
      valid = false;
    }

    setFieldErrors(errors);
    return valid;
  };

  const handleChange = (field: keyof LoginFormFields) => (e: React.ChangeEvent<HTMLInputElement>): void => {
    setFields((prev) => ({ ...prev, [field]: e.target.value }));
    if (fieldErrors[field]) {
      setFieldErrors((prev) => ({ ...prev, [field]: '' }));
    }
    if (formError) {
      setFormError('');
    }
  };

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>): Promise<void> => {
    e.preventDefault();

    if (!validate()) return;

    setFormError('');
    setIsSubmitting(true);

    try {
      const response = await apiClient.post<LoginSuccessEnvelope>('/auth/login/', {
        username: fields.username.trim(),
        password: fields.password,
      });

      const { access, refresh, userId } = response.data.data;

      // Store tokens in AuthContext (+ localStorage mirror via auth.tsx)
      login({ accessToken: access, refreshToken: refresh }, userId);

      // Navigate to the preserved intended path or default landing
      navigate(intendedPath, { replace: true });
    } catch (err) {
      if (err instanceof ApiRequestError) {
        if (err.code === 'AUTHENTICATION_ERROR') {
          setFormError(err.message);
        } else if (err.code === 'VALIDATION_ERROR') {
          if (err.details) {
            setFieldErrors({
              username: err.details.username?.[0] ?? '',
              password: err.details.password?.[0] ?? '',
            });
          } else {
            setFormError(err.message);
          }
        } else {
          setFormError(err.message);
        }
      } else {
        setFormError('An unexpected error occurred. Please try again.');
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-slate-950 px-4">
      <div className="w-full max-w-md rounded-lg border border-slate-700 bg-slate-900 p-8 shadow-md">
        <h1 className="mb-1 text-2xl font-semibold text-slate-100">Sign in</h1>
        <p className="mb-6 text-sm text-slate-400">Enter your credentials to continue.</p>

        {/* Post-registration success notice */}
        {justRegistered && (
          <div
            role="status"
            className="mb-5 rounded-md border border-emerald-500/40 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-400"
          >
            Account created successfully. Please sign in.
          </div>
        )}

        {/* Form-level error banner */}
        {formError && (
          <div
            role="alert"
            className="mb-5 rounded-md border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-400"
          >
            {formError}
          </div>
        )}

        <form onSubmit={handleSubmit} noValidate className="flex flex-col gap-5">
          {/* Username field */}
          <div className="flex flex-col gap-1">
            <label htmlFor="login-username" className="text-sm font-medium text-slate-300">
              Username
            </label>
            <input
              id="login-username"
              type="text"
              autoComplete="username"
              value={fields.username}
              onChange={handleChange('username')}
              disabled={isSubmitting}
              className={cn(
                'rounded-md border bg-slate-800 px-3 py-2 text-sm text-slate-100',
                'placeholder:text-slate-500',
                'focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-900',
                'disabled:cursor-not-allowed disabled:opacity-50',
                fieldErrors.username
                  ? 'border-rose-500'
                  : 'border-slate-700 hover:border-slate-600',
              )}
              placeholder="your-username"
              aria-invalid={Boolean(fieldErrors.username)}
              aria-describedby={fieldErrors.username ? 'login-username-error' : undefined}
            />
            {fieldErrors.username && (
              <p id="login-username-error" className="text-xs text-rose-500">
                {fieldErrors.username}
              </p>
            )}
          </div>

          {/* Password field */}
          <div className="flex flex-col gap-1">
            <label htmlFor="login-password" className="text-sm font-medium text-slate-300">
              Password
            </label>
            <input
              id="login-password"
              type="password"
              autoComplete="current-password"
              value={fields.password}
              onChange={handleChange('password')}
              disabled={isSubmitting}
              className={cn(
                'rounded-md border bg-slate-800 px-3 py-2 text-sm text-slate-100',
                'placeholder:text-slate-500',
                'focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-900',
                'disabled:cursor-not-allowed disabled:opacity-50',
                fieldErrors.password
                  ? 'border-rose-500'
                  : 'border-slate-700 hover:border-slate-600',
              )}
              placeholder="••••••••"
              aria-invalid={Boolean(fieldErrors.password)}
              aria-describedby={fieldErrors.password ? 'login-password-error' : undefined}
            />
            {fieldErrors.password && (
              <p id="login-password-error" className="text-xs text-rose-500">
                {fieldErrors.password}
              </p>
            )}
          </div>

          {/* Submit */}
          <button
            type="submit"
            disabled={isSubmitting}
            className={cn(
              'mt-1 flex items-center justify-center gap-2 rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white',
              'hover:bg-indigo-500 active:bg-indigo-700',
              'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-900',
              'disabled:cursor-not-allowed disabled:opacity-50',
              'transition-colors',
            )}
          >
            {isSubmitting ? (
              <>
                <Spinner />
                Signing in…
              </>
            ) : (
              'Sign in'
            )}
          </button>
        </form>

        <p className="mt-6 text-center text-sm text-slate-400">
          No account?{' '}
          <Link
            to="/register"
            className="text-indigo-400 hover:text-indigo-300 focus-visible:rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
          >
            Register
          </Link>
        </p>
      </div>
    </div>
  );
};

// ─── Spinner ─────────────────────────────────────────────────────────────────

const Spinner = () => (
  <svg
    className="h-4 w-4 animate-spin"
    xmlns="http://www.w3.org/2000/svg"
    fill="none"
    viewBox="0 0 24 24"
    aria-hidden="true"
  >
    <circle
      className="opacity-25"
      cx="12"
      cy="12"
      r="10"
      stroke="currentColor"
      strokeWidth="4"
    />
    <path
      className="opacity-75"
      fill="currentColor"
      d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z"
    />
  </svg>
);

export default LoginPage;
