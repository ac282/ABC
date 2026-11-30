import { chromium } from 'playwright'
const browser = await chromium.launch({ executablePath: 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe', headless: true, args: ['--enable-unsafe-swiftshader'] })
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
const errors = []
page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
page.on('pageerror', (e) => errors.push(e.message))
await page.goto('http://127.0.0.1:8765/', { waitUntil: 'networkidle' })
await page.evaluate(() => localStorage.setItem('axis6.camera.v1', JSON.stringify({ mode: 'stream', streamUrl: 'http://127.0.0.1:8101/snapshot', deviceId: '' })))
await page.reload({ waitUntil: 'networkidle' })
await page.waitForTimeout(700)
await page.locator('button.dock-tab').filter({ hasText: '摄像头' }).click()
await page.waitForTimeout(3000)
const img = page.locator('.camera-feed-image')
console.log('IMG_COUNT', await img.count())
if (await img.count()) {
  console.log('IMG_NATURAL', await img.evaluate((el) => [el.naturalWidth, el.naturalHeight, el.complete]))
}
console.log('ERRORS', errors)
await page.screenshot({ path: '../docs/screenshots/openmv-camera-app.png' })
await browser.close()
