// Types for `import.meta.env`. The app reads its configuration at runtime from /config.json
// (see `config.ts`), never from `VITE_*` variables: Vite would bake those into the bundle at
// build time, so one build could not be promoted from staging to production (ADR 0007).

interface ViteTypeOptions {
  // Only Vite's own keys (MODE, DEV, PROD, ...) exist: any `VITE_*` use is a type error.
  strictImportMetaEnv: unknown
}
