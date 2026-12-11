// The one typed HTTP client for the Accrubook API.
// Every path, parameter and response type comes from `schema.d.ts`,
// which is generated from the backend's OpenAPI contract.

import createClient, { type Client } from 'openapi-fetch'

import type { paths } from './schema'

export type ApiClient = Client<paths>

/**
 * Created once at startup, from the API URL in config.json (see `bootstrap.tsx`), and handed
 * to components through `ApiClientContext`, so nothing reads configuration at import time.
 */
export function createApiClient(baseUrl: string): ApiClient {
  return createClient<paths>({
    baseUrl,
    // Look up fetch on every call instead of saving it once at creation time,
    // so anything that replaces globalThis.fetch later (MSW in tests) is respected.
    fetch: (request) => globalThis.fetch(request),
  })
}
