// Usage: node deploy/writeDeployFiles.ts <build-dir> <api-base-url>
// Adds config.json and _headers for one environment to a finished build. Any problem stops
// the deploy before anything is uploaded.

import { readdirSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

import { buildDeployFiles, checkBuildOutput } from './deployFiles.ts'

const [buildDir, apiBaseUrl] = process.argv.slice(2)
if (!buildDir || !apiBaseUrl) {
  console.error('usage: node deploy/writeDeployFiles.ts <build-dir> <api-base-url>')
  process.exit(2)
}

try {
  checkBuildOutput(readdirSync(buildDir))
  const files = buildDeployFiles(apiBaseUrl)
  for (const [name, content] of Object.entries(files)) {
    // flag "wx": fail instead of overwriting, in case the check above ever misses a file.
    writeFileSync(join(buildDir, name), content, { flag: 'wx' })
  }
  console.log(`Wrote config.json and _headers to ${buildDir} for ${apiBaseUrl}.`)
} catch (error) {
  console.error(error instanceof Error ? error.message : error)
  process.exit(1)
}
