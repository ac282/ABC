import { chromium } from 'playwright'
const browser = await chromium.launch({ executablePath: 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe', headless: true, args: ['--enable-unsafe-swiftshader'] })
const page = await browser.newPage({ viewport: { width: 1750, height: 963 } })
await page.goto('http://127.0.0.1:8765/', { waitUntil: 'networkidle' })
await page.getByRole('tab', { name: /通信终端/ }).click()
await page.waitForTimeout(700)
const m = await page.evaluate(() => {
  const box = (sel) => {
    const el = document.querySelector(sel)
    if (!el) return null
    const r = el.getBoundingClientRect()
    return { top: +r.top.toFixed(1), bottom: +r.bottom.toFixed(1), height: +r.height.toFixed(1), scrollHeight: el.scrollHeight, overflow: getComputedStyle(el).overflow }
  }
  return {
    inner: { w: innerWidth, h: innerHeight },
    dock: box('.operations-dock'),
    body: box('.dock-body'),
    content: box('.console-content'),
    main: box('.console-main'),
    toolbar: box('.console-toolbar'),
    scroll: box('.terminal-scroll'),
    input: box('.console-input-row'),
    send: box('.send-btn')
  }
})
console.log(JSON.stringify(m, null, 2))
await page.screenshot({ path: '../artifacts/console-layout-1750.png' })
await browser.close()
