import { chromium } from 'playwright'
const browser = await chromium.launch({ executablePath: 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe', headless: true, args: ['--enable-unsafe-swiftshader'] })
const page = await browser.newPage({ viewport: { width: 640, height: 480 } })
await page.goto('http://127.0.0.1:8101/', { waitUntil: 'domcontentloaded', timeout: 10000 })
await page.evaluate(() => { document.body.innerHTML = '<img id="t" src="/snapshot">' })
await page.waitForTimeout(2500)
console.log('NATURAL', await page.locator('#t').evaluate((el) => [el.naturalWidth, el.naturalHeight, el.complete]))
await page.screenshot({ path: '../docs/screenshots/openmv-snapshot-test.png' })
await browser.close()
