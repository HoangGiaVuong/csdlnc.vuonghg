/**
 * Axios client — single shared instance (HLD §7.5).
 *
 * Request interceptor:  injects Authorization: Bearer <accessToken> from localStorage.
 * Response interceptor: on 401 AUTHENTICATION_ERROR → one transparent refresh then replay;
 *                       refresh failure → clear auth storage + redirect /login;
 *                       all errors normalised to the §4.1 error object shape.
 */

import axios, {
  AxiosError,
  AxiosResponse,
  InternalAxiosRequestConfig,
} from 'axios';

// ─── Error types (HLD §4.1) ──────────────────────────────────────────────────

export interface ApiErrorBody {
  code: string;
  message: string;
  details?: Record<string, string[]>;
}

export class ApiRequestError extends Error {
  public readonly code: string;
  public readonly status: number;
  public readonly details?: Record<string, string[]>;

  constructor(code: string, message: string, status: number, details?: Record<string, string[]>) {
    super(message);
    this.name = 'ApiRequestError';
    this.code = code;
    this.status = status;
    this.details = details;
  }
}

// ─── Storage keys (must match auth.tsx) ──────────────────────────────────────

const STORAGE_KEY_ACCESS = 'auth_access_token';
const STORAGE_KEY_REFRESH = 'auth_refresh_token';
const STORAGE_KEY_USER_ID = 'auth_user_id';

// ─── API base URL — with safe fallback (defense-in-depth: build arg is primary fix) ───

const API_BASE: string =
  import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api/v1';

// ─── Instance ─────────────────────────────────────────────────────────────────

export const apiClient = axios.create({
  baseURL: API_BASE,
  headers: {
    'Content-Type': 'application/json',
  },
});

// ─── Refresh-in-flight guard ──────────────────────────────────────────────────

let isRefreshing = false;
let pendingQueue: Array<{
  resolve: (token: string) => void;
  reject: (err: unknown) => void;
}> = [];

const drainQueue = (token: string | null, err: unknown): void => {
  pendingQueue.forEach(({ resolve, reject }) => {
    if (token) {
      resolve(token);
    } else {
      reject(err);
    }
  });
  pendingQueue = [];
};

// ─── Request interceptor — token injection ───────────────────────────────────

apiClient.interceptors.request.use(
  (config: InternalAxiosRequestConfig): InternalAxiosRequestConfig => {
    const token = localStorage.getItem(STORAGE_KEY_ACCESS);
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error: unknown) => Promise.reject(error),
);

// ─── Response interceptor — transparent refresh + error normalisation ─────────

apiClient.interceptors.response.use(
  (response: AxiosResponse): AxiosResponse => response,

  async (error: unknown) => {
    if (!axios.isAxiosError(error)) {
      return Promise.reject(error);
    }

    const axiosError = error as AxiosError<{ error: ApiErrorBody }>;
    const originalRequest = axiosError.config as InternalAxiosRequestConfig & { _retry?: boolean };

    // Network error — no response received
    if (!axiosError.response) {
      return Promise.reject(
        new ApiRequestError('NETWORK_ERROR', 'Network error — no response received', 0),
      );
    }

    const { status, data } = axiosError.response;
    const apiError = data?.error;

    // Transparent token refresh on 401 AUTHENTICATION_ERROR (HLD §7.5, §4.4)
    if (
      status === 401 &&
      apiError?.code === 'AUTHENTICATION_ERROR' &&
      !originalRequest._retry
    ) {
      const storedRefresh = localStorage.getItem(STORAGE_KEY_REFRESH);

      if (!storedRefresh) {
        clearAuthAndRedirect();
        return Promise.reject(
          new ApiRequestError(
            apiError?.code ?? 'AUTHENTICATION_ERROR',
            apiError?.message ?? 'Authentication required',
            status,
            apiError?.details,
          ),
        );
      }

      if (isRefreshing) {
        // Queue this request until the in-flight refresh resolves
        return new Promise<AxiosResponse>((resolve, reject) => {
          pendingQueue.push({
            resolve: (token) => {
              originalRequest.headers.Authorization = `Bearer ${token}`;
              resolve(apiClient(originalRequest));
            },
            reject,
          });
        });
      }

      originalRequest._retry = true;
      isRefreshing = true;

      try {
        // POST /api/v1/auth/refresh/ — backend confirmed path (backend/api/urls.py)
        const refreshResponse = await axios.post<{ access: string }>(
          `${API_BASE}/auth/refresh/`,
          { refresh: storedRefresh },
          { headers: { 'Content-Type': 'application/json' } },
        );

        const newAccessToken = refreshResponse.data.access;

        localStorage.setItem(STORAGE_KEY_ACCESS, newAccessToken);

        drainQueue(newAccessToken, null);
        isRefreshing = false;

        originalRequest.headers.Authorization = `Bearer ${newAccessToken}`;
        return apiClient(originalRequest);
      } catch (refreshError) {
        isRefreshing = false;
        drainQueue(null, refreshError);
        clearAuthAndRedirect();
        return Promise.reject(
          new ApiRequestError('AUTHENTICATION_ERROR', 'Session expired. Please log in again.', 401),
        );
      }
    }

    // All other errors — normalise to §4.1 shape
    return Promise.reject(
      new ApiRequestError(
        apiError?.code ?? 'UNKNOWN_ERROR',
        apiError?.message ?? 'An unexpected error occurred',
        status,
        apiError?.details,
      ),
    );
  },
);

// ─── Auth clear helper ────────────────────────────────────────────────────────

const clearAuthAndRedirect = (): void => {
  localStorage.removeItem(STORAGE_KEY_ACCESS);
  localStorage.removeItem(STORAGE_KEY_REFRESH);
  localStorage.removeItem(STORAGE_KEY_USER_ID);
  window.location.href = '/login';
};
