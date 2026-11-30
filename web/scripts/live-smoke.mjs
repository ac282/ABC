import { chromium } from 'playwright'
const browser = await chromium.launch({ executablePath: 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe', headless: true, args: ['--enable-unsafe-swiftshader'] })
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
const errors = []
page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
page.on('pageerror', (e) => errors.push(e.message))
await page.goto('http://127.0.0.1:8765/', { waitUntil: 'networkidle' })
await page.waitForSelector('.joint-row')
await page.getByRole('tab', { name: '末端夹爪' }).click()
await page.waitForTimeout(600)
const state = await page.evaluate(async () => {
  const s = await (await fetch('/api/state')).json()
  return { mode: s.mode, protocol: s.connection.protocol, drive: s.safety.driveEnabled, tx: s.connection.bytesTx, gripper: s.gripper }
})
const disabled = await page.getByRole('button', { name: '张开', exact: true }).isDisabled()
console.log(JSON.stringify({ state, disabled, errors }))
await page.screenshot({ path: '../artifacts/live-gripper.png' })
await browser.close()
