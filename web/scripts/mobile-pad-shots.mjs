import { chromium } from 'playwright'
const browser = await chromium.launch({ executablePath: 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe', headless: true, args: ['--enable-unsafe-swiftshader'] })
const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 })
const page = await context.newPage()
const errors = []
page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
page.on('pageerror', (e) => errors.push(e.message))
await page.goto('http://127.0.0.1:8765/', { waitUntil: 'networkidle' })
await page.waitForTimeout(1200)
await page.screenshot({ path: '../docs/screenshots/mobile-pad-portrait.png' })
console.log('PORTRAIT', await page.evaluate(() => {
  const r = document.querySelector('.mobile-pad')?.getBoundingClientRect()
  return { inner: [innerWidth, innerHeight], pad: r && [r.width, r.height], scroll: document.documentElement.scrollHeight }
}))
await page.setViewportSize({ width: 844, height: 390 })
await page.waitForTimeout(600)
await page.screenshot({ path: '../docs/screenshots/mobile-pad-landscape.png' })
console.log('LANDSCAPE', await page.evaluate(() => {
  const r = document.querySelector('.mobile-pad')?.getBoundingClientRect()
  return { inner: [innerWidth, innerHeight], pad: r && [r.width, r.height], scroll: document.documentElement.scrollHeight }
}))
console.log('ERRORS', errors)
await browser.close()
