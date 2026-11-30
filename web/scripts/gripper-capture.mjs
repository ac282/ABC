import { chromium } from 'playwright'
import path from 'node:path'
const browser = await chromium.launch({ executablePath: 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe', headless: true, args: ['--enable-unsafe-swiftshader'] })
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
const errors = []
page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
page.on('pageerror', (e) => errors.push(e.message))
await page.evaluate?.(() => {})
await fetch('http://127.0.0.1:8766/api/gripper', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ action: 'set', value: 68 }) })
await page.goto('http://127.0.0.1:8766/', { waitUntil: 'networkidle' })
await page.waitForSelector('.joint-row')
await page.getByRole('tab', { name: '末端夹爪' }).click()
await page.waitForTimeout(1800)
await page.screenshot({ path: path.resolve('../docs/screenshots/gripper.png') })
console.log('GRIPPER TEXT', (await page.locator('.gripper-panel').innerText()).slice(0, 300))
console.log('ERRORS', JSON.stringify(errors))
await browser.close()
