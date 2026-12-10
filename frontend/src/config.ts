// Runtime configuration, read once from /config.json before the app renders.
// The build is the same for every environment (ADR 0007: build once, promote the same files);
// each deploy writes its own config.json next to it. Same idea as `backend/config/env.py`:
// fail fast with a clear message instead of failing later with a confusing network error.

export type AppConfig = {
  readonly apiBaseUrl: string
}

/** Absolute path, so the file is found from any route the SPA serves. */
export const CONFIG_PATH = '/config.json'

export class ConfigError extends Error {
  override name = 'ConfigError'
}

function requireHttpUrl(name: string, value: unknown): string {
  if (typeof value !== 'string' || value === '') {
    throw new ConfigError(`${name} is not set in ${CONFIG_PATH}.`)
  }
  if (!URL.canParse(value)) {
    throw new ConfigError(`${name} must be an absolute URL, got "${value}".`)
  }
  const { protocol } = new URL(value)
  if (protocol !== 'http:' && protocol !== 'https:') {
    throw new ConfigError(`${name} must use http or https, got "${protocol}".`)
  }
  return value
}

/** Validates the parsed contents of config.json. */
export function parseConfig(raw: unknown): AppConfig {
  if (typeof raw !== 'object' || raw === null || Array.isArray(raw)) {
    throw new ConfigError(`${CONFIG_PATH} must contain a JSON object.`)
  }
  const { apiBaseUrl } = raw as Record<string, unknown>
  return { apiBaseUrl: requireHttpUrl('apiBaseUrl', apiBaseUrl) }
}

/**
 * Fetches and validates config.json. `no-store`: after a deploy, the browser must never use
 * an older copy that points somewhere else.
 */
export async function fetchConfig(): Promise<AppConfig> {
  const url = new URL(CONFIG_PATH, globalThis.location.origin)
  const response = await globalThis.fetch(url, { cache: 'no-store' })
  if (!response.ok) {
    throw new ConfigError(`${CONFIG_PATH} could not be loaded (HTTP ${response.status}).`)
  }
  let raw: unknown
  try {
    raw = await response.json()
  } catch {
    throw new ConfigError(`${CONFIG_PATH} is not valid JSON.`)
  }
  return parseConfig(raw)
}
