import { chromium } from 'playwright'
const browser = await chromium.launch({ executablePath: 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe', headless: true, args: ['--enable-unsafe-swiftshader'] })
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
const errors = []
page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
page.on('pageerror', (e) => errors.push(e.message))
await page.goto('http://127.0.0.1:8765/', { waitUntil: 'networkidle' })
await page.waitForTimeout(1600)
await page.getByRole('tab', { name: /通信终端/ }).click()
await page.waitForTimeout(800)
const m = await page.evaluate(() => {
  const box = (sel) => {
    const el = document.querySelector(sel)
    if (!el) return null
    const r = el.getBoundingClientRect()
    return { top: +r.top.toFixed(1), bottom: +r.bottom.toFixed(1), height: +r.height.toFixed(1) }
  }
  return { inner: { w: innerWidth, h: innerHeight }, dock: box('.operations-dock'), content: box('.console-content'), input: box('.console-input-row'), send: box('.send-btn') }
})
console.log(JSON.stringify(m))
await page.screenshot({ path: '../docs/screenshots/console-panel.png' })
console.log('ERRORS', errors)
await browser.close()
