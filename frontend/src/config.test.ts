import { http, HttpResponse } from 'msw'
import { describe, expect, it, vi } from 'vitest'

import { ConfigError, fetchConfig, parseConfig } from './config'
import { configUrl } from './test/handlers'
import { server } from './test/server'

describe('parseConfig', () => {
  it.each(['http://localhost:8000', 'https://api.accrubook.com'])('accepts %s', (url) => {
    expect(parseConfig({ apiBaseUrl: url })).toEqual({ apiBaseUrl: url })
  })

  it.each([undefined, '', 42])('rejects a missing or non-string apiBaseUrl (%j)', (value) => {
    expect(() => parseConfig({ apiBaseUrl: value })).toThrow(
      new ConfigError('apiBaseUrl is not set in /config.json.'),
    )
  })

  it.each(['/api', 'localhost', 'not a url'])('rejects a non-absolute URL (%s)', (value) => {
    expect(() => parseConfig({ apiBaseUrl: value })).toThrow(/must be an absolute URL/)
  })

  it.each(['ftp://files.example.com', 'javascript:alert(1)'])('rejects %s', (value) => {
    expect(() => parseConfig({ apiBaseUrl: value })).toThrow(/must use http or https/)
  })

  it.each([null, 'http://api.test', ['http://api.test']])('rejects a non-object (%j)', (raw) => {
    expect(() => parseConfig(raw)).toThrow(/must contain a JSON object/)
  })
})

describe('fetchConfig', () => {
  it('loads config.json from the page origin', async () => {
    await expect(fetchConfig()).resolves.toEqual({ apiBaseUrl: 'http://api.test' })
  })

  it('asks the browser not to use a cached copy', async () => {
    // MSW rebuilds the request without its cache mode, so check the call itself.
    const fetchSpy = vi.spyOn(globalThis, 'fetch')
    try {
      await fetchConfig()

      expect(fetchSpy).toHaveBeenCalledWith(new URL(configUrl), { cache: 'no-store' })
    } finally {
      fetchSpy.mockRestore()
    }
  })

  it('fails with the HTTP status when the file is missing', async () => {
    server.use(http.get(configUrl, () => new HttpResponse(null, { status: 404 })))

    await expect(fetchConfig()).rejects.toThrow(
      new ConfigError('/config.json could not be loaded (HTTP 404).'),
    )
  })

  it('fails when the file is not JSON', async () => {
    server.use(http.get(configUrl, () => HttpResponse.text('<!doctype html>')))

    await expect(fetchConfig()).rejects.toThrow(new ConfigError('/config.json is not valid JSON.'))
  })
})
