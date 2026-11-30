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
page.on('console', (m) => { if (m.type() === 'error') errors.push('CONSOLE ' + m.text()) })
page.on('pageerror', (e) => errors.push('PAGEERROR ' + e.message))
await page.goto('http://127.0.0.1:8765/', { waitUntil: 'networkidle', timeout: 30000 })
await page.waitForSelector('.joint-row')
await page.waitForTimeout(1600)
await page.screenshot({ path: path.resolve('../artifacts/screen-11-manual.png') })

const state = async () => page.evaluate(async () => (await (await fetch('/api/state')).json()))
let before = await state()
console.log('MODE', before.mode, before.connection.port, before.connection.protocol)
console.log('DEVICE', JSON.stringify(before.device))
console.log('JOINTS BEFORE', JSON.stringify(before.targets))
await page.locator('.joint-row').nth(0).locator('.step-btn').last().click()
await page.waitForTimeout(1000)
let after = await state()
console.log('JOINTS AFTER JOG', JSON.stringify(after.targets))
const jointDelta = after.targets[0] - before.targets[0]
console.log('JOG DELTA', jointDelta)

// E-stop and reset
await page.locator('.estop-button').click()
await page.waitForTimeout(700)
let estopState = await state()
console.log('ESTOP', estopState.safety.estop)
await page.screenshot({ path: path.resolve('../artifacts/screen-12-estop.png') })
await page.locator('.alert-banner').getByRole('button', { name: '复位急停', exact: true }).click()
await page.locator('.alert-banner').getByRole('button', { name: '确认复位急停', exact: true }).click()
await page.waitForTimeout(700)
estopState = await state()
console.log('ESTOP AFTER RESET', estopState.safety.estop)

// Cartesian view
await page.getByRole('tab', { name: '笛卡尔空间' }).click()
await page.waitForTimeout(500)
await page.screenshot({ path: path.resolve('../artifacts/screen-13-cartesian.png') })
const cartBox = await page.locator('.cart-submit').boundingBox()
console.log('CART SUBMIT BOX', JSON.stringify(cartBox))
await page.getByRole('tab', { name: '关节空间' }).click()

// Sequence view
await page.locator('.rail-btn').filter({ hasText: '轨迹' }).click()
await page.waitForSelector('.sequence-workspace')
await page.waitForTimeout(1200)
await page.screenshot({ path: path.resolve('../artifacts/screen-14-sequence.png') })
const seqBoxes = await page.evaluate(() => {
  const box = (sel) => { const el = document.querySelector(sel); if (!el) return null; const r = el.getBoundingClientRect(); return { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height), scrollH: el.scrollHeight } }
  return {
    main: box('.sequence-main'),
    table: box('.step-table'),
    plot: box('.trajectory-plot'),
    plotSvg: box('.plot-canvas svg'),
    run: box('.run-panel'),
    aside: box('.aside-scroll'),
    editor: box('.step-inspector'),
  }
})
console.log('SEQUENCE BOXES', JSON.stringify(seqBoxes))
console.log('PLOT FOOT TEXT', await page.locator('.selected-readout').innerText())

// Start program
await page.locator('.run-main').click()
await page.waitForTimeout(1200)
let running = await state()
console.log('PROGRAM RUNNING', running.program?.status, running.program?.index, running.program?.stepName)
await page.screenshot({ path: path.resolve('../artifacts/screen-15-program-running.png') })
if (running.program?.status === 'running') {
  await page.getByRole('button', { name: '停止', exact: true }).last().click()
  await page.waitForTimeout(500)
}
let stopped = await state()
console.log('PROGRAM STOPPED', stopped.program?.status)

// Diagnostics
await page.locator('.rail-btn').filter({ hasText: '诊断' }).click()
await page.waitForSelector('.diagnostics-workspace')
await page.waitForTimeout(1000)
await page.screenshot({ path: path.resolve('../artifacts/screen-16-diagnostics.png') })
const diag = await page.evaluate(() => {
  const box = (sel) => { const el = document.querySelector(sel); if (!el) return null; const r = el.getBoundingClientRect(); return { y: Math.round(r.y), h: Math.round(r.height), visible: r.bottom <= window.innerHeight && r.top >= 0 } }
  return {
    command: box('.diag-command'),
    commandInput: box('.diag-command-input'),
    terminal: box('.diag-terminal-scroll'),
    jointRows: document.querySelectorAll('.joint-readout-row').length,
    overflow: document.documentElement.scrollWidth > window.innerWidth,
  }
})
console.log('DIAG LAYOUT', JSON.stringify(diag))

// Connection dialog
await page.locator('.device-pill').click()
await page.waitForTimeout(500)
await page.screenshot({ path: path.resolve('../artifacts/screen-17-connection.png') })
console.log('DIALOG CHIP TEXT', (await page.locator('.link-summary').innerText()).replace(/\n/g, ' | '))
await page.keyboard.press('Escape')
await page.waitForTimeout(600)
console.log('DIALOG CLOSED', await page.locator('dialog.connection-dialog').evaluate((el) => !el.open))

// Desktop 1280
await page.setViewportSize({ width: 1280, height: 800 })
await page.goto('http://127.0.0.1:8765/#manual', { waitUntil: 'networkidle' })
await page.waitForSelector('.joint-row')
await page.waitForTimeout(1000)
await page.screenshot({ path: path.resolve('../artifacts/screen-18-1280.png') })
console.log('OVERFLOW 1280', await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth))

// Mobile
await page.setViewportSize({ width: 390, height: 844 })
await page.goto('http://127.0.0.1:8765/#manual', { waitUntil: 'networkidle' })
await page.waitForSelector('.joint-row')
await page.waitForTimeout(1000)
await page.screenshot({ path: path.resolve('../artifacts/screen-19-mobile.png'), fullPage: true })
const mobile = await page.evaluate(() => ({
  overflow: document.documentElement.scrollWidth > window.innerWidth,
  scrollWidth: document.documentElement.scrollWidth,
  innerWidth: window.innerWidth,
  headerHeight: document.querySelector('.app-header')?.getBoundingClientRect().height,
  railBottom: document.querySelector('.tool-rail')?.getBoundingClientRect().bottom,
  bodyScrollHeight: document.body.scrollHeight,
}))
console.log('MOBILE', JSON.stringify(mobile))
await page.locator('.rail-btn').filter({ hasText: '轨迹' }).click()
await page.waitForTimeout(800)
await page.screenshot({ path: path.resolve('../artifacts/screen-20-mobile-sequence.png'), fullPage: true })
console.log('ERRORS', JSON.stringify(errors, null, 2))
await browser.close()
