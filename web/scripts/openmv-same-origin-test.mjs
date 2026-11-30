import { chromium } from 'playwright'
const browser = await chromium.launch({ executablePath: 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe', headless: true, args: ['--enable-unsafe-swiftshader'] })
const page = await browser.newPage({ viewport: { width: 640, height: 480 } })
const errors = []
page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
page.on('pageerror', (e) => errors.push(e.message))
await page.goto('http://127.0.0.1:8101/', { waitUntil: 'domcontentloaded', timeout: 10000 })
await page.waitForTimeout(4000)
console.log('NATURAL', await page.locator('img').evaluate((el) => [el.naturalWidth, el.naturalHeight, el.complete]))
console.log('ERRORS', errors)
await page.screenshot({ path: '../docs/screenshots/openmv-same-origin-test.png' })
await browser.close()
