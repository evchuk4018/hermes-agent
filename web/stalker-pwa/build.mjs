import { createHash } from 'node:crypto'
import { readFile, readdir, writeFile } from 'node:fs/promises'
import { build } from 'vite'
import react from '@vitejs/plugin-react'

const root = import.meta.dirname
const live = process.argv.includes('--live')
const outDir = root + (live ? '/dist-live' : '/dist')
await build({
  root,
  configFile: false,
  base: './',
  publicDir: 'static',
  plugins: [react(), { name: 'stalker-mode', transformIndexHtml(html) {
    return live ? html.replace('<title>Stalker · Demo</title>', '<meta name="stalker-mode" content="live"><title>Stalker</title>') : html
  }}],
  build: { outDir, emptyOutDir: true }
})

if (live) {
  const path = outDir + '/manifest.webmanifest'
  const manifest = JSON.parse(await readFile(path, 'utf8'))
  manifest.description = 'Personal Stalker assistant'
  await writeFile(path, JSON.stringify(manifest))
  // Build a separate non-caching live push worker. Live enrollment remains
  // disabled until explicitly provisioned; never register the demo worker.
  await build({
    root, configFile: false,
    build: { emptyOutDir: false, outDir, lib: {
      entry: root + '/push-worker.ts', name: 'StalkerPush', formats: ['iife'],
      fileName: () => 'push-worker.js'
    }}
  })
  process.exit(0) // Authenticated live pages and messages are never precached.
}

// Only files from this clean, isolated build can enter the shell. Pin every
// byte so a redirect, login page or partially published release fails closed.
const digest = bytes => createHash('sha256').update(bytes).digest('base64')
const files = {}
for (const path of (await readdir(outDir, { recursive: true })).sort()) {
  if (path === 'assets') continue
  if (!/^(index\.html|manifest\.webmanifest|frog-(180|192|512)\.png|assets\/[\w.-]+\.(js|css|woff2?|ttf))$/.test(path)) {
    throw new Error('Unexpected shell file ' + path)
  }
  files[path] = 'sha256-' + digest(await readFile(outDir + '/' + path))
}
const worker = await readFile(root + '/worker.js', 'utf8')
const version = digest(JSON.stringify(files) + worker)
await writeFile(outDir + '/sw.js',
  'const files = ' + JSON.stringify(files) + '\nconst version = ' + JSON.stringify(version) + '\n' + worker)
