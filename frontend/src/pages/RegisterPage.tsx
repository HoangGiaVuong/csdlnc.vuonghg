/**
 * RegisterPage — Stage 7 implementation (HLD §7.7, §7.1, §5, §4.1).
 *
 * Dark-themed centered card, single-column controlled form.
 * Validates on submit (required fields, password min-length).
 * On success: backend returns { data: { userId, username } } — NO tokens —
 *   so the page redirects to /login with a success state message.
 * On 409 CONFLICT (duplicate username): form-level banner.
 * On 400 VALIDATION_ERROR: inline field errors when details present,
 *   otherwise form-level banner.
 *
 * API: POST /api/v1/auth/register/
 * Request body: { username: string, password: string }
 * Success (201): { data: { userId: number, username: string } }
 * No tokens returned — caller must log in separately.
 */

import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ApiRequestError, apiClient } from '../api/client';
import { cn } from '../lib/utils';

// ─── Types ────────────────────────────────────────────────────────────────────

interface RegisterFormFields {
  username: string;
  password: string;
}

interface RegisterFieldErrors {
  username: string;
  password: string;
}

interface RegisterSuccessEnvelope {
  data: {
    userId: number;
    username: string;
  };
}

// ─── Constants ────────────────────────────────────────────────────────────────

const PASSWORD_MIN_LENGTH = 8;

// ─── Component ───────────────────────────────────────────────────────────────

const RegisterPage = () => {
  const navigate = useNavigate();

  const [fields, setFields] = useState<RegisterFormFields>({ username: '', password: '' });
  const [fieldErrors, setFieldErrors] = useState<RegisterFieldErrors>({ username: '', password: '' });
  const [formError, setFormError] = useState<string>('');
  const [isSubmitting, setIsSubmitting] = useState(false);

  const validate = (): boolean => {
    const errors: RegisterFieldErrors = { username: '', password: '' };
    let valid = true;

    if (!fields.username.trim()) {
      errors.username = 'Username is required.';
      valid = false;
    }
    if (!fields.password) {
      errors.password = 'Password is required.';
      valid = false;
    } else if (fields.password.length < PASSWORD_MIN_LENGTH) {
      errors.password = `Password must be at least ${PASSWORD_MIN_LENGTH} characters.`;
      valid = false;
    }

    setFieldErrors(errors);
    return valid;
  };

  const handleChange = (field: keyof RegisterFormFields) => (e: React.ChangeEvent<HTMLInputElement>): void => {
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
      await apiClient.post<RegisterSuccessEnvelope>('/auth/register/', {
        username: fields.username.trim(),
        password: fields.password,
      });

      // Backend returns { data: { userId, username } } — no tokens issued.
      // Redirect to /login so the user can sign in with their new credentials.
      navigate('/login', {
        replace: true,
        state: { registered: true, username: fields.username.trim() },
      });
    } catch (err) {
      if (err instanceof ApiRequestError) {
        if (err.code === 'CONFLICT') {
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
        <h1 className="mb-1 text-2xl font-semibold text-slate-100">Create account</h1>
        <p className="mb-6 text-sm text-slate-400">Choose a username and a strong password.</p>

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
            <label htmlFor="register-username" className="text-sm font-medium text-slate-300">
              Username
            </label>
            <input
              id="register-username"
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
              aria-describedby={fieldErrors.username ? 'register-username-error' : undefined}
            />
            {fieldErrors.username && (
              <p id="register-username-error" className="text-xs text-rose-500">
                {fieldErrors.username}
              </p>
            )}
          </div>

          {/* Password field */}
          <div className="flex flex-col gap-1">
            <label htmlFor="register-password" className="text-sm font-medium text-slate-300">
              Password
            </label>
            <input
              id="register-password"
              type="password"
              autoComplete="new-password"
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
              placeholder="Min. 8 characters"
              aria-invalid={Boolean(fieldErrors.password)}
              aria-describedby={fieldErrors.password ? 'register-password-error' : undefined}
            />
            {fieldErrors.password && (
              <p id="register-password-error" className="text-xs text-rose-500">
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
                Creating account…
              </>
            ) : (
              'Create account'
            )}
          </button>
        </form>

        <p className="mt-6 text-center text-sm text-slate-400">
          Already have an account?{' '}
          <Link
            to="/login"
            className="text-indigo-400 hover:text-indigo-300 focus-visible:rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
          >
            Sign in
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

export default RegisterPage;
