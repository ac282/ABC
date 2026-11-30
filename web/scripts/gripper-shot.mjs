import { chromium } from 'playwright'
const browser = await chromium.launch({ executablePath: 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe', headless: true, args: ['--enable-unsafe-swiftshader'] })
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
const errors = []
page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
page.on('pageerror', (e) => errors.push(e.message))
await page.goto('http://127.0.0.1:8765/', { waitUntil: 'networkidle' })
await page.waitForTimeout(1800)
await page.screenshot({ path: '../docs/screenshots/gripper-new-iso.png' })
await page.locator('button').filter({ hasText: '正视' }).first().click()
await page.waitForTimeout(1000)
await page.screenshot({ path: '../docs/screenshots/gripper-new-front.png' })
console.log('ERRORS', errors)
await browser.close()
