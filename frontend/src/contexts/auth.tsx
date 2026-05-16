import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from 'react';

// ─── Types ───────────────────────────────────────────────────────────────────

export interface AuthTokens {
  accessToken: string;
  refreshToken: string;
}

export interface AuthState {
  accessToken: string | null;
  refreshToken: string | null;
  userId: number | null;
  isAuthenticated: boolean;
  isInitialised: boolean;
}

export interface AuthContextType extends AuthState {
  login: (tokens: AuthTokens, userId: number) => void;
  logout: () => void;
  setAccessToken: (accessToken: string) => void;
}

// ─── Storage keys ────────────────────────────────────────────────────────────

const STORAGE_KEY_ACCESS = 'auth_access_token';
const STORAGE_KEY_REFRESH = 'auth_refresh_token';
const STORAGE_KEY_USER_ID = 'auth_user_id';

// ─── Context ─────────────────────────────────────────────────────────────────

const AuthContext = createContext<AuthContextType | null>(null);

// ─── Provider ────────────────────────────────────────────────────────────────

export const AuthProvider = ({ children }: { children: React.ReactNode }) => {
  const [accessToken, setAccessTokenState] = useState<string | null>(null);
  const [refreshToken, setRefreshTokenState] = useState<string | null>(null);
  const [userId, setUserId] = useState<number | null>(null);
  const [isInitialised, setIsInitialised] = useState(false);

  // Restore session from localStorage on mount (HLD §7.3, §5.1)
  useEffect(() => {
    const storedAccess = localStorage.getItem(STORAGE_KEY_ACCESS);
    const storedRefresh = localStorage.getItem(STORAGE_KEY_REFRESH);
    const storedUserId = localStorage.getItem(STORAGE_KEY_USER_ID);

    if (storedAccess && storedRefresh && storedUserId) {
      setAccessTokenState(storedAccess);
      setRefreshTokenState(storedRefresh);
      setUserId(Number(storedUserId));
    }

    setIsInitialised(true);
  }, []);

  const login = useCallback((tokens: AuthTokens, incomingUserId: number) => {
    localStorage.setItem(STORAGE_KEY_ACCESS, tokens.accessToken);
    localStorage.setItem(STORAGE_KEY_REFRESH, tokens.refreshToken);
    localStorage.setItem(STORAGE_KEY_USER_ID, String(incomingUserId));

    setAccessTokenState(tokens.accessToken);
    setRefreshTokenState(tokens.refreshToken);
    setUserId(incomingUserId);
  }, []);

  // Client-side only logout (HLD §5.2: no server call)
  const logout = useCallback(() => {
    localStorage.removeItem(STORAGE_KEY_ACCESS);
    localStorage.removeItem(STORAGE_KEY_REFRESH);
    localStorage.removeItem(STORAGE_KEY_USER_ID);

    setAccessTokenState(null);
    setRefreshTokenState(null);
    setUserId(null);
  }, []);

  // Called by the Axios response interceptor after a successful token refresh
  const setAccessToken = useCallback((newAccessToken: string) => {
    localStorage.setItem(STORAGE_KEY_ACCESS, newAccessToken);
    setAccessTokenState(newAccessToken);
  }, []);

  const value = useMemo<AuthContextType>(
    () => ({
      accessToken,
      refreshToken,
      userId,
      isAuthenticated: accessToken !== null,
      isInitialised,
      login,
      logout,
      setAccessToken,
    }),
    [accessToken, refreshToken, userId, isInitialised, login, logout, setAccessToken],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
};

// ─── Consumer hook ────────────────────────────────────────────────────────────

export const useAuth = (): AuthContextType => {
  const ctx = useContext(AuthContext);
  if (ctx === null) {
    throw new Error('useAuth must be used within an <AuthProvider>');
  }
  return ctx;
};
