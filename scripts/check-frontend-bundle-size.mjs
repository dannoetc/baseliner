#!/usr/bin/env node
import { readdirSync, statSync } from 'node:fs'
import path from 'node:path'

function parseArgs(argv) {
  const args = {}
  for (let i = 0; i < argv.length; i += 1) {
    const token = argv[i]
    if (!token.startsWith('--')) continue
    const key = token.slice(2)
    const value = argv[i + 1]
    args[key] = value
    i += 1
  }
  return args
}

function kb(bytes) {
  return bytes / 1024
}

const args = parseArgs(process.argv.slice(2))
const app = args.app || 'frontend'
const assetsDir = args.assets
const maxEntryKb = Number(args['max-entry-kb'] ?? NaN)
const maxChunkKb = Number(args['max-chunk-kb'] ?? NaN)

if (!assetsDir || Number.isNaN(maxEntryKb) || Number.isNaN(maxChunkKb)) {
  console.error(
    'Usage: node scripts/check-frontend-bundle-size.mjs --app <name> --assets <dist/assets> --max-entry-kb <n> --max-chunk-kb <n>'
  )
  process.exit(2)
}

const files = readdirSync(assetsDir)
  .filter((file) => file.endsWith('.js'))
  .map((file) => {
    const fullPath = path.join(assetsDir, file)
    return { file, bytes: statSync(fullPath).size }
  })
  .sort((a, b) => b.bytes - a.bytes)

if (files.length === 0) {
  console.error(`[${app}] No JavaScript assets found in ${assetsDir}`)
  process.exit(1)
}

const entryCandidates = files.filter((item) => item.file.startsWith('index-'))
if (entryCandidates.length === 0) {
  console.error(`[${app}] Could not determine entry chunk (expected index-*.js in ${assetsDir})`)
  process.exit(1)
}

const entry = entryCandidates[0]
const largestChunk = files[0]

console.log(`[${app}] Entry chunk: ${entry.file} (${kb(entry.bytes).toFixed(1)} KiB)`)
console.log(`[${app}] Largest chunk: ${largestChunk.file} (${kb(largestChunk.bytes).toFixed(1)} KiB)`)
console.log(`[${app}] Top JS assets:`)
for (const item of files.slice(0, 8)) {
  console.log(`  - ${item.file}: ${kb(item.bytes).toFixed(1)} KiB`)
}

let failed = false
if (kb(entry.bytes) > maxEntryKb) {
  failed = true
  console.error(
    `[${app}] Entry chunk budget exceeded: ${kb(entry.bytes).toFixed(1)} KiB > ${maxEntryKb.toFixed(1)} KiB`
  )
}
if (kb(largestChunk.bytes) > maxChunkKb) {
  failed = true
  console.error(
    `[${app}] Largest chunk budget exceeded: ${kb(largestChunk.bytes).toFixed(1)} KiB > ${maxChunkKb.toFixed(1)} KiB`
  )
}

if (failed) process.exit(1)
console.log(`[${app}] Bundle budgets passed.`)
