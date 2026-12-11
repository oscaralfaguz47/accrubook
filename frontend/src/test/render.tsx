import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import type { ReactElement } from 'react'

import { ApiClientContext } from '../api/apiClientContext'
import { createApiClient } from '../api/client'
import { TEST_API_BASE_URL } from './handlers'

/**
 * Renders `ui` inside a fresh QueryClient and an API client for the test API URL that the
 * MSW handlers answer. Retries are off so error tests fail at once; the real retry policy
 * has its own tests in queryClient.test.ts.
 */
export function renderWithQueryClient(ui: ReactElement) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return {
    queryClient,
    ...render(
      <ApiClientContext value={createApiClient(TEST_API_BASE_URL)}>
        <QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>
      </ApiClientContext>,
    ),
  }
}
