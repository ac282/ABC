import { chromium } from 'playwright'
const browser = await chromium.launch({ executablePath: 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe', headless: true })
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } })
for (const url of ['https://openmv.io/pages/download', 'https://singtown.com/openmv-download/', 'https://openmv.cc/']) {
  try {
    await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 30000 })
    await page.waitForTimeout(4000)
    console.log('=== ' + url + ' ===')
    const items = await page.locator('a').evaluateAll((as) => as.map((a) => ({ text: (a.innerText || '').trim().slice(0, 80), href: a.href })).filter((x) => /download|windows|ide|openmv|.exe|.zip/i.test(x.text + ' ' + x.href)))
    console.log(JSON.stringify(items.slice(0, 40), null, 2))
  } catch (e) { console.log('FAIL ' + url + ' ' + e.message) }
}
await page.screenshot({ path: '../docs/screenshots/openmv-download-page.png' })
await browser.close()
