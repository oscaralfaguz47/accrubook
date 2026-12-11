import { describe, expect, it } from 'vitest'

import { buildDeployFiles, checkBuildOutput, DeployFilesError } from './deployFiles.ts'

const API = 'https://api-staging.example.app'

/** Parses _headers into { path: { header: value } }, the way the platform reads it. */
function parseHeaders(text: string): Record<string, Record<string, string>> {
  const rules: Record<string, Record<string, string>> = {}
  let current: Record<string, string> | undefined
  for (const line of text.split('\n')) {
    if (line.trim() === '' || line.startsWith('#')) continue
    if (!line.startsWith(' ')) {
      current = rules[line] = {}
      continue
    }
    const separator = line.indexOf(':')
    current![line.slice(0, separator).trim()] = line.slice(separator + 1).trim()
  }
  return rules
}

function csp(apiBaseUrl = API): Map<string, string> {
  const all = parseHeaders(buildDeployFiles(apiBaseUrl)._headers)['/*']!
  return new Map(
    all['Content-Security-Policy']!.split(';').map((directive) => {
      const [name, ...values] = directive.trim().split(' ')
      return [name!, values.join(' ')]
    }),
  )
}

describe('buildDeployFiles', () => {
  it('writes config.json with the API URL, in the shape the app parses', () => {
    expect(JSON.parse(buildDeployFiles(API)['config.json'])).toEqual({ apiBaseUrl: API })
  })

  it('lets the page connect only to itself and the API origin', () => {
    expect(csp(`${API}/v1/`).get('connect-src')).toBe(`'self' ${API}`)
  })

  it.each([
    ['default-src', "'self'"],
    ['script-src', "'self'"],
    ['style-src', "'self'"],
    ['object-src', "'none'"],
    ['base-uri', "'none'"],
    ['frame-ancestors', "'none'"],
  ])('sets %s to %s', (directive, value) => {
    expect(csp().get(directive)).toBe(value)
  })

  it('never allows inline or evaluated scripts', () => {
    expect(buildDeployFiles(API)._headers).not.toMatch(/unsafe-inline|unsafe-eval|\*\s*;/)
  })

  it('sets the other security headers on every path', () => {
    expect(parseHeaders(buildDeployFiles(API)._headers)['/*']).toMatchObject({
      'Strict-Transport-Security': 'max-age=31536000',
      'X-Content-Type-Options': 'nosniff',
      'X-Frame-Options': 'DENY',
      'Referrer-Policy': 'strict-origin-when-cross-origin',
      'Cross-Origin-Opener-Policy': 'same-origin',
    })
  })

  it('caches hashed assets forever and config.json never', () => {
    const rules = parseHeaders(buildDeployFiles(API)._headers)
    expect(rules['/assets/*']).toEqual({
      'Cache-Control': 'public, max-age=31536000, immutable',
    })
    expect(rules['/config.json']).toEqual({ 'Cache-Control': 'no-store' })
  })

  it.each([
    ['http://api.example.app', /must use https/],
    ['api.example.app', /must be an absolute URL/],
    ['https://user:secret@api.example.app', /credentials, a query or a fragment/],
    ['https://api.example.app/?x=1', /credentials, a query or a fragment/],
  ])('refuses %s', (url, message) => {
    expect(() => buildDeployFiles(url)).toThrow(message)
  })
})

describe('checkBuildOutput', () => {
  it('accepts a normal build', () => {
    expect(() => checkBuildOutput(['index.html', 'assets'])).not.toThrow()
  })

  it('refuses a build with no index.html at the top level', () => {
    expect(() => checkBuildOutput(['dist'])).toThrow('no index.html')
  })

  it.each(['config.json', '_headers', '_redirects', '404.html'])(
    'refuses a build with %s',
    (name) => {
      expect(() => checkBuildOutput(['index.html', name])).toThrow(DeployFilesError)
    },
  )
})
