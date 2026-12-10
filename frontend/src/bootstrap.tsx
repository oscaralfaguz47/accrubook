import { QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import type { Root } from 'react-dom/client'

import App from './App.tsx'
import { ApiClientContext } from './api/apiClientContext'
import { createApiClient } from './api/client'
import { createQueryClient } from './api/queryClient'
import { type AppConfig, fetchConfig } from './config'
import { StartupError } from './StartupError'

/**
 * Starts the app: loads config.json, then renders the app with an API client for that URL.
 * Config is not server state, so it is loaded here once, outside TanStack Query.
 */
export async function startApp(root: Root): Promise<void> {
  root.render(<output>Loading Accrubook…</output>)

  let config: AppConfig
  try {
    config = await fetchConfig()
  } catch (error) {
    root.render(<StartupError error={error} />)
    return
  }

  root.render(
    <StrictMode>
      <ApiClientContext value={createApiClient(config.apiBaseUrl)}>
        <QueryClientProvider client={createQueryClient()}>
          <App />
        </QueryClientProvider>
      </ApiClientContext>
    </StrictMode>,
  )
}
