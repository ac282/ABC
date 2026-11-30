import { chromium } from 'playwright'
const browser = await chromium.launch({ executablePath: 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe', headless: true, args: ['--enable-unsafe-swiftshader'] })
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
await page.goto('http://127.0.0.1:8765/#diagnostics', { waitUntil: 'networkidle' })
await page.waitForTimeout(900)
const boxes = await page.evaluate(() => {
  const selectors = ['.app-body', '.diagnostics-workspace', '.diagnostics-main', '.diag-grid', '.terminal-panel', '.diag-terminal', '.diag-terminal-scroll', '.diag-command', '.chart-panel', '.diagnostics-aside', '.aside-scroll', '.control-panel', '.operations-dock', '.twin-stage', '.stage-canvas-shell', '.sequence-workspace', '.step-table-scroll', '.aside-scroll']
  const out = {}
  for (const sel of selectors) {
    const el = document.querySelector(sel)
    if (!el) { out[sel] = null; continue }
    const r = el.getBoundingClientRect()
    out[sel] = { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height), scrollH: el.scrollHeight, scrollW: el.scrollWidth }
  }
  return out
})
console.log(JSON.stringify(boxes, null, 2))
const style = await page.evaluate(() => {
  const el = document.querySelector('.diag-command')
  if (!el) return null
  const s = getComputedStyle(el)
  return { display: s.display, height: s.height, overflow: s.overflow }
})
console.log(JSON.stringify(style))
await browser.close()
