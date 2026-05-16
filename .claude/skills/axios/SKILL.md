---
name: axios
description: Axios HTTP client reference for frontend implementation. Load when writing API integration — instance creation, auth token interceptor, error normalisation interceptor, typed responses, and request cancellation.
user-invocable: false
---

## Purpose

This skill covers the Axios HTTP client patterns used in the frontend. All API calls go through a single shared Axios instance configured in `src/lib/api-client.ts`. Apply these patterns when writing the API client module and any service that calls the backend.

---

## Instance Creation

Create one Axios instance at the module level in `src/lib/api-client.ts`. Never call `axios.get()` or `axios.post()` directly — always use the shared instance:

```ts
import axios from 'axios';

export const apiClient = axios.create({
  baseURL: import.meta.env.VITE_API_URL,
  headers: {
    'Content-Type': 'application/json',
  },
});
```

Import `apiClient` from this module everywhere the API is accessed.

---

## Request Interceptor — Auth Token Injection

Attach the JWT token to every outgoing request:

```ts
import { InternalAxiosRequestConfig } from 'axios';

apiClient.interceptors.request.use(
  (config: InternalAxiosRequestConfig) => {
    const token = localStorage.getItem('access_token');
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;  // must return config
  },
  (error) => Promise.reject(error)
);
```

**Key points:**
- The callback must return `config` — returning nothing silently drops the request
- Read the token from wherever auth state is persisted (localStorage, sessionStorage, etc.)
- If you need to read from React state, pass a getter function — do not import context directly into the module

---

## Response Interceptor — Error Normalisation

Catch all non-2xx responses and throw a typed `ApiError` so calling code receives a consistent error type:

```ts
import axios, { AxiosError, AxiosResponse } from 'axios';

// Error shape matching the backend cross-cutting contracts envelope
export interface ApiError {
  code: string;
  message: string;
  details?: Record<string, string[]>;
}

export class ApiRequestError extends Error {
  constructor(
    public readonly code: string,
    message: string,
    public readonly status: number,
    public readonly details?: Record<string, string[]>
  ) {
    super(message);
    this.name = 'ApiRequestError';
  }
}

apiClient.interceptors.response.use(
  (response: AxiosResponse) => response,  // pass through 2xx

  (error: AxiosError<{ error: ApiError }>) => {
    if (error.response) {
      const { status, data } = error.response;
      const apiError = data?.error;

      if (status === 401) {
        localStorage.removeItem('access_token');
        window.location.href = '/login';
      }

      return Promise.reject(
        new ApiRequestError(
          apiError?.code ?? 'UNKNOWN_ERROR',
          apiError?.message ?? 'An unexpected error occurred',
          status,
          apiError?.details
        )
      );
    }

    if (error.request) {
      return Promise.reject(
        new ApiRequestError('NETWORK_ERROR', 'Network error — no response received', 0)
      );
    }

    return Promise.reject(error);
  }
);
```

After this interceptor is registered, all service functions receive either the `AxiosResponse` or an `ApiRequestError` — never a raw `AxiosError`.

---

## Typed Responses

Use TypeScript generics to type the response data. The generic `T` maps to `response.data`:

```ts
interface User {
  id: string;
  email: string;
  name: string;
}

interface ApiEnvelope<T> {
  data: T;
}

// GET single resource
const response = await apiClient.get<ApiEnvelope<User>>('/users/42');
const user: User = response.data.data;

// GET list
const listResponse = await apiClient.get<ApiEnvelope<User[]>>('/users');
const users: User[] = listResponse.data.data;

// POST
const created = await apiClient.post<ApiEnvelope<User>>('/users', { name: 'Alice', email: 'alice@example.com' });
const newUser: User = created.data.data;
```

Always match the generic type to the actual API response envelope shape from the cross-cutting contracts.

---

## Request Cancellation

Use `AbortController` to cancel in-flight requests. The `CancelToken` API is deprecated since Axios v0.22.0 — do not use it:

```ts
const controller = new AbortController();

apiClient.get<ApiEnvelope<User[]>>('/users', {
  signal: controller.signal,
});

// Cancel the request
controller.abort();
```

**`useEffect` cleanup pattern** — cancel on unmount to prevent state updates on unmounted components:

```ts
useEffect(() => {
  const controller = new AbortController();

  const fetchUsers = async () => {
    try {
      const res = await apiClient.get<ApiEnvelope<User[]>>('/users', {
        signal: controller.signal,
      });
      setUsers(res.data.data);
    } catch (err) {
      if (axios.isCancel(err)) return;  // aborted — not a real error
      setError(err as ApiRequestError);
    } finally {
      setIsLoading(false);
    }
  };

  fetchUsers();

  return () => controller.abort();
}, []);
```

---

## Service Layer Pattern

Each resource has a service module that wraps `apiClient` calls. Services are imported by container components and custom hooks — never called directly from components:

```ts
// src/services/user.service.ts
import { apiClient, ApiEnvelope } from '../lib/api-client';
import { User, CreateUserRequest } from '../types/user';

export const userService = {
  async getAll(): Promise<User[]> {
    const res = await apiClient.get<ApiEnvelope<User[]>>('/users');
    return res.data.data;
  },

  async getById(id: string): Promise<User> {
    const res = await apiClient.get<ApiEnvelope<User>>(`/users/${id}`);
    return res.data.data;
  },

  async create(data: CreateUserRequest): Promise<User> {
    const res = await apiClient.post<ApiEnvelope<User>>('/users', data);
    return res.data.data;
  },
};
```
