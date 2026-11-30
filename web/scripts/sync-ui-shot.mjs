import { chromium } from 'playwright'
const browser = await chromium.launch({ executablePath: 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe', headless: true, args: ['--enable-unsafe-swiftshader'] })
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
const errors = []
page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
page.on('pageerror', (e) => errors.push(e.message))
await page.goto('http://127.0.0.1:8765/', { waitUntil: 'networkidle' })
await page.waitForSelector('.bus-panel')
await page.waitForTimeout(4200)
console.log('JOINTS', await page.evaluate(async () => (await (await fetch('/api/state')).json()).joints))
console.log('TABS', (await page.locator('.control-tabs').innerText()).replace(/\n/g, ' | '))
await page.screenshot({ path: '../docs/screenshots/bus-joints-sync.png' })
console.log('ERRORS', errors)
await browser.close()
