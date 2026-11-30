import { chromium } from 'playwright'
const browser = await chromium.launch({ executablePath: 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe', headless: true, args: ['--enable-unsafe-swiftshader'] })
const page = await browser.newPage({ viewport: { width: 640, height: 480 } })
const errors = []
page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
page.on('pageerror', (e) => errors.push(e.message))
await page.goto('http://127.0.0.1:8765/', { waitUntil: 'networkidle' })
await page.evaluate(() => {
  document.body.innerHTML = '<img id="t" style="width:640px;height:480px" src="http://127.0.0.1:8101/stream">'
})
await page.waitForTimeout(3000)
console.log('NATURAL', await page.locator('#t').evaluate((el) => [el.naturalWidth, el.naturalHeight, el.complete]))
console.log('ERRORS', errors)
await page.screenshot({ path: '../docs/screenshots/openmv-cors-test.png' })
await browser.close()
