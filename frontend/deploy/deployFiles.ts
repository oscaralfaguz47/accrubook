// The two files a deploy adds to the SPA build, per environment (ADR 0007: build once, promote
// the same files). `config.json` tells the app where its API is; `_headers` sets the security
// headers, whose Content-Security-Policy may connect to that API only.

/** Files the build must never contain: each deploy writes its own, and a top-level 404.html
 * would turn off the single-page-application fallback to index.html. */
export const FORBIDDEN_IN_BUILD = ['config.json', '_headers', '_redirects', '404.html'] as const

export class DeployFilesError extends Error {
  override name = 'DeployFilesError'
}

/**
 * Fails unless the build output is a finished SPA at the top level (an archive with an extra
 * folder level would otherwise deploy a site with no index.html), or if it already holds a
 * file the deploy writes or must not ship.
 */
export function checkBuildOutput(topLevelNames: readonly string[]): void {
  if (!topLevelNames.includes('index.html')) {
    throw new DeployFilesError('The build has no index.html at its top level.')
  }
  const found = FORBIDDEN_IN_BUILD.filter((name) => topLevelNames.includes(name))
  if (found.length > 0) {
    throw new DeployFilesError(`The build must not contain ${found.join(', ')}.`)
  }
}

/** A deployed API is HTTPS only, and only its origin goes into the CSP. */
function requireHttpsOrigin(apiBaseUrl: string): string {
  if (!URL.canParse(apiBaseUrl)) {
    throw new DeployFilesError(`The API URL must be an absolute URL, got "${apiBaseUrl}".`)
  }
  const url = new URL(apiBaseUrl)
  if (url.protocol !== 'https:') {
    throw new DeployFilesError(`The API URL must use https, got "${url.protocol}".`)
  }
  if (url.username || url.password || url.search || url.hash) {
    throw new DeployFilesError('The API URL must not contain credentials, a query or a fragment.')
  }
  return url.origin
}

const SECURITY_HEADERS = (apiOrigin: string): readonly string[] => [
  // Only our own files run; the app may call itself (config.json) and its API, nothing else.
  'Content-Security-Policy: ' +
    [
      "default-src 'self'",
      "script-src 'self'",
      "style-src 'self'",
      "img-src 'self' data:",
      "font-src 'self'",
      `connect-src 'self' ${apiOrigin}`,
      "object-src 'none'",
      "base-uri 'none'",
      "form-action 'self'",
      "frame-ancestors 'none'",
      'upgrade-insecure-requests',
    ].join('; '),
  // No includeSubDomains or preload: the site runs on a hostname we do not own (workers.dev).
  'Strict-Transport-Security: max-age=31536000',
  'X-Content-Type-Options: nosniff',
  // frame-ancestors above, plus the older header for browsers that ignore CSP.
  'X-Frame-Options: DENY',
  'Referrer-Policy: strict-origin-when-cross-origin',
  'Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=(), usb=()',
  'Cross-Origin-Opener-Policy: same-origin',
]

/** Builds config.json and _headers for one environment's API URL. */
export function buildDeployFiles(apiBaseUrl: string): { 'config.json': string; _headers: string } {
  const apiOrigin = requireHttpsOrigin(apiBaseUrl)
  const rule = (path: string, headers: readonly string[]) =>
    [path, ...headers.map((header) => `  ${header}`)].join('\n')
  return {
    'config.json': `${JSON.stringify({ apiBaseUrl }, null, 2)}\n`,
    _headers:
      [
        '# Written at deploy time by frontend/deploy/writeDeployFiles.ts. Do not edit.',
        rule('/*', SECURITY_HEADERS(apiOrigin)),
        // Hashed file names: a changed file gets a new name, so caching forever is safe.
        rule('/assets/*', ['Cache-Control: public, max-age=31536000, immutable']),
        // Read at every start: after a deploy the new API URL applies at once.
        rule('/config.json', ['Cache-Control: no-store']),
      ].join('\n\n') + '\n',
  }
}
