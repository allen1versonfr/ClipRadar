// Screenshots of the mockups at 2x (serve.py must be running): node shoot.mjs [port]
import { createRequire } from 'module'
import { dirname, join } from 'path'
import { fileURLToPath } from 'url'
const require = createRequire(import.meta.url)
const { chromium } = require('playwright')
const here = dirname(fileURLToPath(import.meta.url))
const port = process.argv[2] ?? '8765'
const pages = ['results', 'exports-views', 'not-enough', 'link-missing', 'settings-views']
const browser = await chromium.launch()
const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 })
for (const p of pages) {
  await page.goto(`http://127.0.0.1:${port}/docs/images/plans/learning-from-views/mockups/${p}.html`)
  await page.evaluate(() => document.fonts.ready)
  await page.screenshot({ path: join(here, '..', `${p}.png`), fullPage: true })
  console.log('shot', p)
}
await browser.close()
