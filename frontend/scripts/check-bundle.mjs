// Initial-load JavaScript budget: the entry script and the chunks index.html preloads,
// gzipped. MapLibre is excluded: it loads with the map pages, not before first paint.
//   npm run build && npm run check:bundle
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { gzipSync } from 'node:zlib'

const BUDGET = 250 * 1024
const dist = new URL('../dist/', import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1')
const html = readFileSync(join(dist, 'index.html'), 'utf8')

const files = new Set()
for (const [, src] of html.matchAll(/<script[^>]+type="module"[^>]+src="([^"]+)"/g)) files.add(src)
for (const [, href] of html.matchAll(/<link[^>]+rel="modulepreload"[^>]+href="([^"]+)"/g)) files.add(href)
if (files.size === 0) {
  console.error('No entry script found in dist/index.html. Run `npm run build` first.')
  process.exit(1)
}

const rows = []
let total = 0
for (const file of files) {
  const name = file.replace(/^\//, '')
  if (name.includes('maplibre')) {
    rows.push({ chunk: name, gzip_kb: '(excluded)' })
    continue
  }
  const size = gzipSync(readFileSync(join(dist, name))).length
  total += size
  rows.push({ chunk: name, gzip_kb: (size / 1024).toFixed(1) })
}
console.table(rows)
const verdict = total <= BUDGET ? 'within' : 'OVER'
console.log(`Initial JS: ${(total / 1024).toFixed(1)} KB gzip, ${verdict} the ${BUDGET / 1024} KB budget.`)
process.exit(total <= BUDGET ? 0 : 1)
