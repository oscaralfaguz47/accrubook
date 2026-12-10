import { act, screen } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, describe, expect, it } from 'vitest'

import { startApp } from './bootstrap'
import { configUrl } from './test/handlers'
import { server } from './test/server'

let root: Root | undefined

/** Starts the app in a fresh container, the way main.tsx does, and waits until it settles. */
async function start() {
  const container = document.createElement('div')
  document.body.append(container)
  root = createRoot(container)
  await act(() => startApp(root!))
}

afterEach(() => {
  act(() => root?.unmount())
  root = undefined
  document.body.replaceChildren()
})

describe('startApp', () => {
  it('shows a loading state until config.json arrives', async () => {
    // The handler holds the response until the test releases it. `requested` resolves once
    // the handler runs, so the test never releases a request that has not arrived yet.
    let release: () => void = () => {}
    const requested = new Promise<void>((markRequested) => {
      server.use(
        http.get(configUrl, async () => {
          const gate = new Promise<void>((resolve) => (release = resolve))
          markRequested()
          await gate
          return HttpResponse.json({ apiBaseUrl: 'http://api.test' })
        }),
      )
    })
    const container = document.createElement('div')
    document.body.append(container)
    root = createRoot(container)

    let started: Promise<void> = Promise.resolve()
    act(() => {
      started = startApp(root!)
    })

    expect(screen.getByRole('status')).toHaveTextContent('Loading Accrubook…')
    await requested
    release()
    await act(() => started)
    expect(screen.queryByText('Loading Accrubook…')).not.toBeInTheDocument()
  })

  it('renders the app with an API client for the configured URL', async () => {
    await start()

    // The currency table can only load if the client calls the URL from config.json.
    expect(screen.getByRole('heading', { name: 'Accrubook' })).toBeInTheDocument()
    expect(await screen.findByRole('table', { name: 'Currencies' })).toBeInTheDocument()
  })

  it('shows why it cannot start when config.json is missing', async () => {
    server.use(http.get(configUrl, () => new HttpResponse(null, { status: 404 })))

    await start()

    expect(screen.getByRole('heading', { name: 'Accrubook could not start' })).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent(
      '/config.json could not be loaded (HTTP 404).',
    )
  })

  it('refuses an API URL that is not http or https', async () => {
    server.use(http.get(configUrl, () => HttpResponse.json({ apiBaseUrl: 'javascript:alert(1)' })))

    await start()

    expect(screen.getByRole('alert')).toHaveTextContent('apiBaseUrl must use http or https')
  })

  it('shows a connection message when config.json cannot be fetched at all', async () => {
    server.use(http.get(configUrl, () => HttpResponse.error()))

    await start()

    expect(screen.getByRole('alert')).toHaveTextContent(
      'Could not load the app configuration. Check your connection and reload the page.',
    )
  })
})
