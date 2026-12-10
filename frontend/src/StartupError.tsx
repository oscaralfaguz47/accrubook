import { ConfigError } from './config'

/** Shown instead of the app when it cannot start, for example without a valid config.json. */
export function StartupError({ error }: { error: unknown }) {
  const message =
    error instanceof ConfigError
      ? error.message
      : 'Could not load the app configuration. Check your connection and reload the page.'
  return (
    <main>
      <h1>Accrubook could not start</h1>
      <p role="alert">{message}</p>
    </main>
  )
}
