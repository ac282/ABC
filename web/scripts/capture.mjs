import { chromium } from 'playwright'
import path from 'node:path'

const executablePath = 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe'
const out = process.argv[2] || 'artifacts/console.png'
const width = Number(process.argv[3] || 1440)
const height = Number(process.argv[4] || 900)
const url = process.argv[5] || 'http://127.0.0.1:8765/'

const browser = await chromium.launch({
  executablePath,
  headless: true,
  args: ['--enable-unsafe-swiftshader', '--use-gl=angle', '--use-angle=swiftshader'],
})
const context = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 1 })
const page = await context.newPage()
const messages = []
page.on('console', (message) => {
  if (['error', 'warning'].includes(message.type())) messages.push(message.type().toUpperCase() + ': ' + message.text())
})
page.on('pageerror', (error) => messages.push('PAGEERROR: ' + error.message))
await page.goto(url, { waitUntil: 'networkidle', timeout: 30000 })
await page.waitForTimeout(2400)
await page.screenshot({ path: path.resolve(out), fullPage: false })
const state = await page.evaluate(() => ({
  title: document.title,
  hasCanvas: Boolean(document.querySelector('canvas')),
  bodyText: document.body.innerText.slice(0, 500),
  dimensions: [window.innerWidth, window.innerHeight],
}))
console.log(JSON.stringify({ state, messages }, null, 2))
await browser.close()
