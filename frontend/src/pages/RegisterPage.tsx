/**
 * RegisterPage — redirects to /login.
 *
 * There is no separate registration in this system (HLD §5.1, §7.2).
 * A new account is created automatically on first username-only login.
 * This component exists only to keep the /register route resolvable
 * without a 404, and to satisfy the existing App.tsx + pages/index.ts exports.
 */

import { Navigate } from 'react-router-dom';

const RegisterPage = () => <Navigate to="/login" replace />;

export default RegisterPage;
