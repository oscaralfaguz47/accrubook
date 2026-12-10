import { readFileSync } from 'node:fs'

import react from '@vitejs/plugin-react'
import type { Plugin } from 'vite'
import { defineConfig } from 'vitest/config'

/**
 * Serves `config.development.json` as /config.json, in the dev server only. The build never
 * contains a config.json: each deploy writes its own (ADR 0007), so a forgotten one fails
 * loudly instead of pointing the app at localhost.
 */
function devConfig(): Plugin {
  return {
    name: 'accrubook-dev-config',
    apply: 'serve',
    configureServer(server) {
      server.middlewares.use('/config.json', (_request, response) => {
        response.setHeader('Content-Type', 'application/json')
        response.setHeader('Cache-Control', 'no-store')
        response.end(readFileSync(new URL('config.development.json', import.meta.url)))
      })
    },
  }
}

// https://vite.dev/config/ · https://vitest.dev/config/
export default defineConfig({
  plugins: [react(), devConfig()],
  test: {
    environment: 'jsdom',
    // Only our own code; never `tools/` or anything under node_modules.
    include: ['src/**/*.test.{ts,tsx}', 'deploy/**/*.test.ts'],
    setupFiles: ['./src/test/setup.ts'],
  },
})
