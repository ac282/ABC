import { chromium } from 'playwright'
const browser = await chromium.launch({ executablePath: 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe', headless: true, args: ['--enable-unsafe-swiftshader'] })
const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 })
const page = await context.newPage()
const errors = []
page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
page.on('pageerror', (e) => errors.push(e.message))
await page.goto('http://127.0.0.1:8765/', { waitUntil: 'networkidle' })
await page.waitForTimeout(900)
const stick = page.locator('.left-stick .stick-base')
const box = await stick.boundingBox()
const before = await page.evaluate(async () => (await (await fetch('/api/state')).json()).busServos.pulses[0])
if (box) {
  const cx = box.x + box.width / 2
  const cy = box.y + box.height / 2
  await page.mouse.move(cx, cy)
  await page.mouse.down()
  await page.mouse.move(cx + 28, cy, { steps: 5 })
  await page.waitForTimeout(450)
  await page.mouse.up()
  await page.waitForTimeout(450)
}
const after = await page.evaluate(async () => (await (await fetch('/api/state')).json()).busServos.pulses[0])
console.log('S1', { before, after })
console.log('ERRORS', errors)
await browser.close()
