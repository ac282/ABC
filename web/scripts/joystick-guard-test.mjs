import { chromium } from 'playwright'
const browser = await chromium.launch({ executablePath: 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe', headless: true, args: ['--enable-unsafe-swiftshader'] })
const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 })
const page = await context.newPage()
const errors = []
page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
page.on('pageerror', (e) => errors.push(e.message))
await page.goto('http://127.0.0.1:8765/', { waitUntil: 'networkidle' })
await page.waitForTimeout(900)
const pulse = async () => page.evaluate(async () => (await (await fetch('/api/state')).json()).busServos.pulses[0])
const before = await pulse()
const base = await page.locator('.left-stick .stick-base').boundingBox()
if (base) {
  // Touch the rim, not the thumb: this must not move the joint.
  await page.mouse.click(base.x + 18, base.y + base.height / 2)
  await page.waitForTimeout(400)
}
const afterRim = await pulse()
const thumb = await page.locator('.left-stick .stick-thumb').boundingBox()
if (thumb) {
  const cx = thumb.x + thumb.width / 2
  const cy = thumb.y + thumb.height / 2
  await page.mouse.move(cx, cy)
  await page.mouse.down()
  await page.mouse.move(cx + 26, cy, { steps: 5 })
  await page.waitForTimeout(450)
  await page.mouse.up()
  await page.waitForTimeout(450)
}
const afterGrab = await pulse()
console.log('S1', { before, afterRim, afterGrab })
await page.setViewportSize({ width: 844, height: 390 })
await page.waitForTimeout(500)
const fits = await page.evaluate(() => {
  const pad = document.querySelector('.mobile-pad')?.getBoundingClientRect()
  const a = document.querySelector('.btn-a')?.getBoundingClientRect()
  return { inner: [innerWidth, innerHeight], pad: pad && [pad.width, pad.height], aBottom: a?.bottom, scroll: document.documentElement.scrollHeight }
})
console.log('LANDSCAPE_FIT', fits)
await page.screenshot({ path: '../docs/screenshots/mobile-pad-landscape.png' })
await page.setViewportSize({ width: 390, height: 844 })
await page.waitForTimeout(400)
await page.screenshot({ path: '../docs/screenshots/mobile-pad-portrait.png' })
console.log('ERRORS', errors)
await browser.close()
