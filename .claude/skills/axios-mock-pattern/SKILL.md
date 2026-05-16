---
name: axios-mock-pattern
description: Axios mocking pattern for Vitest frontend tests — vi.mock('axios') at module level, mockResolvedValue/mockRejectedValue per test, vi.clearAllMocks reset, call assertions, custom instance pattern, and complete component test example.
user-invocable: false
---

## Mocking the Default Axios Export

Place `vi.mock('axios')` at the top of the test file (Vitest hoists it automatically). Use `vi.mocked` to get a typed reference.

```ts
import axios from 'axios'
import { vi } from 'vitest'

vi.mock('axios')

const mockedAxios = vi.mocked(axios, true)
```

After this, `axios.get`, `axios.post`, etc. are all `vi.fn()` instances — no real HTTP requests are made.

---

## Per-Test Mock Responses

Set the mock return value inside each `it` block (or in `beforeEach` for shared setup). Use `mockResolvedValue` for success, `mockRejectedValue` for errors.

```ts
// Success — Axios wraps data in a response object
mockedAxios.get.mockResolvedValue({ data: [{ id: 1, name: 'widget' }] })

// Error — match the shape Axios uses for HTTP errors
mockedAxios.post.mockRejectedValue({
  response: { status: 400, data: { error: 'Name is required' } },
})

// Network error (no response object)
mockedAxios.get.mockRejectedValue(new Error('Network Error'))
```

---

## Reset Mocks Between Tests

Reset call counts and return values in `beforeEach` so tests do not affect each other.

```ts
beforeEach(() => {
  vi.clearAllMocks()
})
```

---

## Asserting the Correct Endpoint and Payload

```ts
// Assert the method was called
expect(mockedAxios.post).toHaveBeenCalledTimes(1)

// Assert the exact URL and body
expect(mockedAxios.post).toHaveBeenCalledWith('/api/items', { name: 'widget' })

// Assert URL and body with a partial match (ignores extra fields like headers)
expect(mockedAxios.post).toHaveBeenCalledWith(
  '/api/items',
  expect.objectContaining({ name: 'widget' })
)

// Assert a GET was called with query params
expect(mockedAxios.get).toHaveBeenCalledWith('/api/items', {
  params: { page: 1 },
})
```

---

## Mocking a Custom Axios Instance

When the project uses `axios.create()` to export a configured client (e.g., `src/lib/apiClient.ts`), mock the module rather than the default `axios` import.

```ts
// src/lib/apiClient.ts — exports a custom instance
// export const apiClient = axios.create({ baseURL: '/api' })

vi.mock('../../lib/apiClient', () => ({
  apiClient: {
    get: vi.fn(),
    post: vi.fn(),
    put: vi.fn(),
    delete: vi.fn(),
  },
}))

import { apiClient } from '../../lib/apiClient'
const mockedClient = vi.mocked(apiClient)

// Use exactly like mockedAxios
mockedClient.get.mockResolvedValue({ data: [] })
expect(mockedClient.post).toHaveBeenCalledWith('/items', { name: 'widget' })
```

---

## Complete Component Test Pattern

```ts
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import axios from 'axios'
import { vi, describe, it, beforeEach, expect } from 'vitest'
import { ItemList } from '../../components/ItemList'

vi.mock('axios')
const mockedAxios = vi.mocked(axios, true)

beforeEach(() => {
  vi.clearAllMocks()
})

describe('ItemList', () => {
  it('renders item names returned from the API', async () => {
    mockedAxios.get.mockResolvedValue({ data: [{ id: 1, name: 'widget' }] })
    render(<ItemList />)
    await screen.findByText('widget')
  })

  it('shows an error message when the API returns 500', async () => {
    mockedAxios.get.mockRejectedValue({ response: { status: 500 } })
    render(<ItemList />)
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(/something went wrong/i)
  })

  it('calls POST /api/items with the correct payload on form submit', async () => {
    mockedAxios.get.mockResolvedValue({ data: [] })
    mockedAxios.post.mockResolvedValue({ data: { id: 2, name: 'gadget' } })

    const user = userEvent.setup()
    render(<ItemList />)

    await user.type(screen.getByLabelText('Item name'), 'gadget')
    await user.click(screen.getByRole('button', { name: /add item/i }))

    expect(mockedAxios.post).toHaveBeenCalledWith('/api/items', { name: 'gadget' })
  })
})
```
