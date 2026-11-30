import { chromium } from 'playwright'
import path from 'node:path'

const executablePath = 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe'
const browser = await chromium.launch({
  executablePath,
  headless: true,
  args: ['--enable-unsafe-swiftshader', '--use-gl=angle', '--use-angle=swiftshader'],
})
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
const errors = []
page.on('console', (m) => { if (m.type() === 'error') errors.push('CONSOLE: ' + m.text()) })
page.on('pageerror', (e) => errors.push('PAGEERROR: ' + e.message))
await page.goto('http://127.0.0.1:8765/', { waitUntil: 'networkidle', timeout: 30000 })
await page.waitForTimeout(1200)

async function shot(name) {
  await page.waitForTimeout(700)
  await page.screenshot({ path: path.resolve('../artifacts', name) })
  console.log('SHOT ' + name)
}

// Cartesian tab
await page.getByRole('tab', { name: '笛卡尔空间' }).click()
await shot('screen-03-cartesian.png')

// Program workspace
await page.locator('.rail-btn').filter({ hasText: '轨迹' }).click()
await page.waitForTimeout(900)
await shot('screen-04-sequence.png')
console.log('SEQUENCE TEXT:', (await page.locator('.sequence-workspace').innerText()).slice(0, 700))

// Diagnostics workspace
await page.locator('.rail-btn').filter({ hasText: '诊断' }).click()
await page.waitForTimeout(900)
await shot('screen-05-diagnostics.png')
console.log('DIAG TEXT:', (await page.locator('.diagnostics-workspace').innerText()).slice(0, 400))

// Help dialog
await page.locator('.rail-btn').filter({ hasText: '帮助' }).click()
await page.waitForTimeout(500)
await shot('screen-06-help.png')
await page.keyboard.press('Escape')
await page.waitForTimeout(300)

// Connection dialog
await page.locator('.device-pill').click()
await page.waitForTimeout(700)
await shot('screen-07-connection.png')
console.log('DIALOG OPEN:', await page.locator('dialog.connection-dialog').evaluate((el) => el.open))
await page.keyboard.press('Escape')
await page.waitForTimeout(300)

// Back to manual, jog joint
await page.locator('.rail-btn').filter({ hasText: '操控' }).click()
await page.waitForTimeout(800)
const before = await page.evaluate(async () => (await (await fetch('/api/state')).json()).targets)
await page.locator('.joint-row').nth(0).locator('.step-btn').last().click()
await page.waitForTimeout(800)
const after = await page.evaluate(async () => (await (await fetch('/api/state')).json()).targets)
console.log('JOG', JSON.stringify({ before, after }))
await shot('screen-08-after-jog.png')

// Mobile manual
await page.setViewportSize({ width: 390, height: 844 })
await page.waitForTimeout(1000)
await page.screenshot({ path: path.resolve('../artifacts', 'screen-09-mobile.png'), fullPage: true })
console.log('MOBILE SHOT')
console.log('ERRORS:', JSON.stringify(errors, null, 2))
await browser.close()
