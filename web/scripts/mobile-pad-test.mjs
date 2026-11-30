import { chromium } from 'playwright'
const browser = await chromium.launch({ executablePath: 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe', headless: true, args: ['--enable-unsafe-swiftshader'] })
const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 })
const page = await context.newPage()
const errors = []
page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
page.on('pageerror', (e) => errors.push(e.message))
await page.goto('http://127.0.0.1:8765/', { waitUntil: 'networkidle' })
await page.waitForTimeout(1600)
console.log('MODE', await page.evaluate(() => location.hash), 'PAD', await page.locator('.mobile-pad').count())
console.log('LOCK', await page.locator('.pad-lock').count())
const m1 = await page.evaluate(() => {
  const dock = document.querySelector('.mobile-pad')
  const r = dock?.getBoundingClientRect()
  return { inner: [innerWidth, innerHeight], pad: r && [r.width, r.height], scroll: document.documentElement.scrollHeight }
})
console.log('PORTRAIT', m1)
await page.screenshot({ path: '../artifacts/mobile-portrait.png' })
const stick = page.locator('.left-stick .stick-base')
const box = await stick.boundingBox()
if (box) {
  const cx = box.x + box.width / 2
  const cy = box.y + box.height / 2
  await page.mouse.move(cx, cy)
  await page.mouse.down()
  await page.mouse.move(cx + 22, cy, { steps: 4 })
  await page.waitForTimeout(500)
  await page.mouse.up()
  await page.waitForTimeout(500)
}
console.log('PULSES', await page.evaluate(async () => (await (await fetch('/api/state')).json()).busServos.pulses))
await page.setViewportSize({ width: 844, height: 390 })
await page.waitForTimeout(700)
const m2 = await page.evaluate(() => {
  const dock = document.querySelector('.mobile-pad')
  const r = dock?.getBoundingClientRect()
  return { inner: [innerWidth, innerHeight], pad: r && [r.width, r.height], scroll: document.documentElement.scrollHeight }
})
console.log('LANDSCAPE', m2)
await page.screenshot({ path: '../artifacts/mobile-landscape.png' })
console.log('ERRORS', errors)
await browser.close()
