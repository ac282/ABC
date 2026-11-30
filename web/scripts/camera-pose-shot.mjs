import { chromium } from 'playwright'
const browser = await chromium.launch({ executablePath: 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe', headless: true, args: ['--enable-unsafe-swiftshader'] })
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
const errors = []
page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
page.on('pageerror', (e) => errors.push(e.message))
await page.goto('http://127.0.0.1:8765/', { waitUntil: 'networkidle' })
await page.waitForTimeout(3500)
await page.screenshot({ path: '../docs/screenshots/arm-beauty.png' })
await page.getByRole('button', { name: '正视' }).click()
await page.waitForTimeout(800)
const canvas = page.locator('canvas').first()
const box = await canvas.boundingBox()
if (box) {
  await page.mouse.move(box.x + box.width * 0.5, box.y + box.height * 0.45)
  await page.mouse.wheel(0, -700)
  await page.waitForTimeout(700)
}
await page.screenshot({ path: '../artifacts/camera-pose.png' })
console.log('JOINTS', await page.evaluate(async () => (await (await fetch('/api/state')).json()).joints))
console.log('ERRORS', errors)
await browser.close()
