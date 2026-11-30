import { chromium } from 'playwright'
const browser = await chromium.launch({ executablePath: 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe', headless: true, args: ['--enable-unsafe-swiftshader'] })
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
const errors = []
page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
page.on('pageerror', (e) => errors.push(e.message))
await page.goto('http://127.0.0.1:8765/', { waitUntil: 'networkidle' })
await page.waitForTimeout(4200)
await page.getByRole('tab', { name: /实时数据/ }).click()
await page.waitForTimeout(1500)
await page.screenshot({ path: '../docs/screenshots/data-panel.png' })
console.log('LEGEND', (await page.locator('.legend').innerText()).replace(/\n/g, ' | '))
console.log('ERRORS', errors)
await browser.close()
