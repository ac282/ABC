import { chromium } from 'playwright'
const browser = await chromium.launch({ executablePath: 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe', headless: true, args: ['--enable-unsafe-swiftshader'] })
for (const [w, h] of [[980, 440], [1960, 881], [844, 390], [390, 844]]) {
  const context = await browser.newContext({ viewport: { width: w, height: h }, isMobile: true, hasTouch: true, deviceScaleFactor: 1 })
  const page = await context.newPage()
  await page.goto('http://127.0.0.1:8765/', { waitUntil: 'networkidle' })
  await page.waitForTimeout(700)
  const data = await page.evaluate(() => {
    const a = document.querySelector('.btn-a')?.getBoundingClientRect()
    const pad = document.querySelector('.mobile-pad')?.getBoundingClientRect()
    return { mode: location.hash, inner: [innerWidth, innerHeight], pad: pad && [pad.top, pad.bottom, pad.height], a: a && [a.top, a.bottom], scroll: [document.documentElement.scrollWidth, document.documentElement.scrollHeight] }
  })
  console.log(w + 'x' + h, data)
  await context.close()
}
await browser.close()
