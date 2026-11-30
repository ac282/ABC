import { chromium } from 'playwright'
const browser = await chromium.launch({ executablePath: 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe', headless: true, args: ['--enable-unsafe-swiftshader'] })
const page = await browser.newPage({ viewport: { width: 1750, height: 963 } })
await page.goto('http://127.0.0.1:8765/', { waitUntil: 'networkidle' })
await page.getByRole('tab', { name: /实时数据/ }).click()
await page.waitForTimeout(800)
const m = await page.evaluate(() => {
  const box = (sel) => {
    const el = document.querySelector(sel)
    if (!el) return null
    const r = el.getBoundingClientRect()
    return { top: +r.top.toFixed(1), bottom: +r.bottom.toFixed(1), height: +r.height.toFixed(1), scrollHeight: el.scrollHeight }
  }
  return {
    inner: { w: innerWidth, h: innerHeight },
    dock: box('.operations-dock'),
    tabs: box('.dock-tabs'),
    body: box('.dock-body'),
    data: box('.data-content'),
    chart: box('.dock-chart'),
    trace: box('.joint-trace'),
    canvas: box('.trace-canvas'),
    svg: box('.trace-canvas svg'),
    side: box('.dock-data-side')
  }
})
console.log(JSON.stringify(m, null, 2))
await page.screenshot({ path: '../artifacts/data-layout-1750.png' })
await browser.close()
