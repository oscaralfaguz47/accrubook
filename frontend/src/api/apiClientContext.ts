import { createContext, use } from 'react'

import type { ApiClient } from './client'

/** The API client for this app; `bootstrap.tsx` provides it, tests provide their own. */
export const ApiClientContext = createContext<ApiClient | null>(null)

export function useApiClient(): ApiClient {
  const client = use(ApiClientContext)
  if (!client) {
    throw new Error('useApiClient must be used inside <ApiClientContext value={…}>.')
  }
  return client
}
