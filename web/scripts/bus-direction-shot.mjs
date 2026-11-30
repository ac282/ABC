import { chromium } from 'playwright'
const browser = await chromium.launch({ executablePath: 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe', headless: true, args: ['--enable-unsafe-swiftshader'] })
const page = await browser.newPage({ viewport: { width: 536, height: 1300 } })
const errors = []
page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
page.on('pageerror', (e) => errors.push(e.message))
await page.goto('http://127.0.0.1:8765/', { waitUntil: 'networkidle' })
await page.waitForTimeout(1600)
const panel = page.locator('.bus-panel')
console.log('PANEL', await panel.count())
console.log('DIR', await page.locator('.bus-direction').allInnerTexts())
console.log('ERRORS', errors)
if (await panel.count()) await panel.screenshot({ path: '../docs/screenshots/bus-directions.png' })
await browser.close()
