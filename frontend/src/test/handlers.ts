import { http, HttpResponse } from 'msw'

import type { components, paths } from '../api/schema'
import { CONFIG_PATH } from '../config'

type Currency = components['schemas']['Currency']
type PaginatedCurrencyList = components['schemas']['PaginatedCurrencyList']

/** The API URL tests use. A real-looking origin, never a host that could answer. */
export const TEST_API_BASE_URL = 'http://api.test'

/** Where the app fetches config.json from: the page's own origin (jsdom's URL in tests). */
export const configUrl = new URL(CONFIG_PATH, globalThis.location.origin).href

/** Builds an absolute URL from a path that must exist in the API contract. */
export function apiUrl(path: keyof paths): string {
  return new URL(path, TEST_API_BASE_URL).href
}

export const currencies = [
  { code: 'CRC', name: 'Costa Rican Colon', decimal_places: 2, is_active: true },
  { code: 'JPY', name: 'Japanese Yen', decimal_places: 0, is_active: false },
] satisfies Currency[]

export function currencyPage(results: Currency[]): PaginatedCurrencyList {
  return { count: results.length, next: null, previous: null, results }
}

/** Happy-path handlers. A test overrides one with server.use(...) for its own scenario. */
export const handlers = [
  http.get(configUrl, () => HttpResponse.json({ apiBaseUrl: TEST_API_BASE_URL })),
  http.get(apiUrl('/api/v1/currencies/'), () => HttpResponse.json(currencyPage(currencies))),
]
