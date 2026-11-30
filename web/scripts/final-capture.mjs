import { chromium } from 'playwright'
import fs from 'node:fs'
import path from 'node:path'

const outDir = path.resolve('../docs/screenshots')
const artifacts = path.resolve('../artifacts')
fs.mkdirSync(outDir, { recursive: true })
fs.mkdirSync(artifacts, { recursive: true })

const browser = await chromium.launch({
  executablePath: 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
  headless: true,
  args: ['--enable-unsafe-swiftshader', '--use-gl=angle', '--use-angle=swiftshader'],
})
const errors = []

async function newPage(width = 1440, height = 900) {
  const context = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 1 })
  const page = await context.newPage()
  page.on('console', (m) => { if (m.type() === 'error') errors.push('CONSOLE ' + m.text()) })
  page.on('pageerror', (e) => errors.push('PAGEERROR ' + e.message))
  return page
}

async function captureManual() {
  const page = await newPage()
  await page.goto('http://127.0.0.1:8765/#manual', { waitUntil: 'networkidle' })
  await page.waitForSelector('.joint-row')
  await page.waitForTimeout(3500)
  await page.screenshot({ path: path.join(outDir, 'console.png') })
  await page.screenshot({ path: path.join(artifacts, 'final-console.png') })
  await page.close()
}

async function captureCartesian() {
  const page = await newPage()
  await page.goto('http://127.0.0.1:8765/#manual', { waitUntil: 'networkidle' })
  await page.waitForSelector('.joint-row')
  await page.getByRole('tab', { name: '笛卡尔空间' }).click()
  await page.waitForTimeout(900)
  await page.screenshot({ path: path.join(outDir, 'cartesian.png') })
  await page.close()
}

async function captureSequence() {
  const page = await newPage()
  await page.goto('http://127.0.0.1:8765/#sequence', { waitUntil: 'networkidle' })
  await page.waitForSelector('.sequence-workspace')
  await page.waitForTimeout(1200)
  await page.screenshot({ path: path.join(outDir, 'sequence.png') })
  await page.close()
}

async function captureDiagnostics() {
  const page = await newPage()
  await page.goto('http://127.0.0.1:8765/#diagnostics', { waitUntil: 'networkidle' })
  await page.waitForSelector('.diagnostics-workspace')
  await page.waitForTimeout(3000)
  await page.screenshot({ path: path.join(outDir, 'diagnostics.png') })
  const status = await page.evaluate(async () => {
    const s = await (await fetch('/api/state')).json()
    return { device: s.device, mode: s.mode, tx: s.connection.bytesTx }
  })
  await page.locator('.device-pill').click()
  await page.waitForTimeout(700)
  await page.screenshot({ path: path.join(outDir, 'connection.png') })
  await page.close()
  return status
}

async function captureMobile() {
  const page = await newPage(390, 844)
  await page.goto('http://127.0.0.1:8765/#manual', { waitUntil: 'networkidle' })
  await page.waitForSelector('.joint-row')
  await page.waitForTimeout(2000)
  await page.screenshot({ path: path.join(outDir, 'mobile.png') })
  await page.goto('http://127.0.0.1:8765/#sequence')
  await page.waitForSelector('.sequence-workspace')
  await page.waitForTimeout(900)
  await page.screenshot({ path: path.join(outDir, 'mobile-sequence.png'), fullPage: true })
  await page.close()
}

async function captureDesktop1280() {
  const page = await newPage(1280, 800)
  await page.goto('http://127.0.0.1:8765/#manual', { waitUntil: 'networkidle' })
  await page.waitForSelector('.joint-row')
  await page.waitForTimeout(1200)
  await page.screenshot({ path: path.join(artifacts, 'final-1280.png') })
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)
  await page.close()
  return { overflow }
}

await captureManual()
await captureCartesian()
await captureSequence()
const diagStatus = await captureDiagnostics()
await captureMobile()
const layout1280 = await captureDesktop1280()
console.log(JSON.stringify({ errors, diagStatus, layout1280 }, null, 2))
await browser.close()
