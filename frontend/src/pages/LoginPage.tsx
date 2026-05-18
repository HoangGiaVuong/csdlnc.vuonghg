/**
 * LoginPage — passwordless username-only login (HLD §5.1, §7.2, §7.7).
 *
 * Dev/demo caveat: this is NOT authenticated identity verification. Any username is
 * accepted; a new account is created automatically on first use (NFR-6).
 *
 * Single centered card, ONE username field, NO password field.
 * Client-side validation: trim; non-empty; ≤64 chars; ^[A-Za-z0-9._-]+$.
 * On success: stores tokens via AuthContext.login() then navigates to
 *   intended path (location.state.from) or /movies.
 * On 400 VALIDATION_ERROR: inline field error below the username input.
 * No 401/409 case — login is passwordless and idempotent.
 *
 * API: POST /api/v1/auth/login/
 * Request body: { username: string }
 * Success (200): { data: { access: string, refresh: string, userId: number, username: string } }
 */

import { useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { ApiRequestError, apiClient } from '../api/client';
import { useAuth } from '../contexts/auth';
import { cn } from '../lib/utils';

// ─── Types ────────────────────────────────────────────────────────────────────

interface LoginSuccessData {
  access: string;
  refresh: string;
  userId: number;
  username: string;
}

interface LoginSuccessEnvelope {
  data: LoginSuccessData;
}

interface LoginLocationState {
  from?: string;
}

// ─── Validation ───────────────────────────────────────────────────────────────

const USERNAME_REGEX = /^[A-Za-z0-9._-]+$/;
const USERNAME_MAX_LENGTH = 64;

const validateUsername = (raw: string): string => {
  const trimmed = raw.trim();
  if (!trimmed) {
    return 'Username is required.';
  }
  if (trimmed.length > USERNAME_MAX_LENGTH) {
    return `Username must be ${USERNAME_MAX_LENGTH} characters or fewer.`;
  }
  if (!USERNAME_REGEX.test(trimmed)) {
    return 'Username may only contain letters, numbers, dots, underscores, and hyphens.';
  }
  return '';
};

// ─── Component ───────────────────────────────────────────────────────────────

const LoginPage = () => {
  const navigate = useNavigate();
  const location = useLocation();
  const { login } = useAuth();

  const locationState = location.state as LoginLocationState | null;
  const intendedPath = locationState?.from ?? '/movies';

  const [username, setUsername] = useState('');
  const [usernameError, setUsernameError] = useState('');
  const [formError, setFormError] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);

  const handleChange = (e: React.ChangeEvent<HTMLInputElement>): void => {
    setUsername(e.target.value);
    if (usernameError) {
      setUsernameError('');
    }
    if (formError) {
      setFormError('');
    }
  };

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>): Promise<void> => {
    e.preventDefault();

    const validationMsg = validateUsername(username);
    if (validationMsg) {
      setUsernameError(validationMsg);
      return;
    }

    setUsernameError('');
    setFormError('');
    setIsSubmitting(true);

    try {
      const response = await apiClient.post<LoginSuccessEnvelope>('/auth/login/', {
        username: username.trim(),
      });

      const { access, refresh, userId } = response.data.data;

      // Store tokens in AuthContext (+ localStorage mirror via auth.tsx).
      // AuthContext.login expects (tokens: AuthTokens, userId: number)
      // where AuthTokens = { accessToken: string; refreshToken: string }.
      login({ accessToken: access, refreshToken: refresh }, userId);

      navigate(intendedPath, { replace: true });
    } catch (err) {
      if (err instanceof ApiRequestError) {
        if (err.code === 'VALIDATION_ERROR') {
          // Backend field-level detail for username
          const usernameDetail = err.details?.username?.[0];
          if (usernameDetail) {
            setUsernameError(usernameDetail);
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
        <p className="mb-2 text-sm text-slate-400">Enter your username to continue.</p>
        <p className="mb-6 text-xs text-slate-500">
          Dev/demo mode — no password required. A new account is created automatically on first use.
        </p>

        {/* Form-level error banner (non-validation API errors) */}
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
              autoFocus
              value={username}
              onChange={handleChange}
              disabled={isSubmitting}
              className={cn(
                'rounded-md border bg-slate-800 px-3 py-2 text-sm text-slate-100',
                'placeholder:text-slate-500',
                'focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-900',
                'disabled:cursor-not-allowed disabled:opacity-50',
                usernameError
                  ? 'border-rose-500'
                  : 'border-slate-700 hover:border-slate-600',
              )}
              placeholder="your-username"
              aria-invalid={Boolean(usernameError)}
              aria-describedby={usernameError ? 'login-username-error' : undefined}
            />
            {usernameError && (
              <p id="login-username-error" role="alert" className="text-xs text-rose-500">
                {usernameError}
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
