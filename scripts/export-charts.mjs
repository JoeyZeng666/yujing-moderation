// Export the exact recorded comparisons shown in the local application. GET only.
import { chromium } from 'playwright'
import { fileURLToPath } from 'node:url'
import { resolve } from 'node:path'

const base = new URL(process.env.LOCAL_URL || 'http://127.0.0.1:8767/')
if (!['localhost', '127.0.0.1'].includes(base.hostname)) throw Error('Use a local report server.')
const output = fileURLToPath(new URL('../results/', import.meta.url))
const channel =
  process.env.BROWSER_CHANNEL || (process.platform === 'win32' ? 'msedge' : 'chromium')
const browser = await chromium.launch({ channel, headless: true })
try {
  const page = await browser.newPage({
    viewport: { width: 1350, height: 980 },
    deviceScaleFactor: 1.25,
  })
  await page.route('**/*', (r) =>
    r.request().method() === 'GET' && new URL(r.request().url()).origin === base.origin
      ? r.continue()
      : r.abort(),
  )
  await page.goto(new URL('#grades', base).href)
  await page.locator('#grades .g-matrices').waitFor({ timeout: 8000 })
  const gradesStyle = await page.addStyleTag({
    content: [
      '#grades{padding:30px;background:#f4f6fb}',
      '#grades .heading{margin-top:0}',
      '#grades .heading h1::before{content:"语境　/　";font-size:18px;color:#364ad8}',
      '#grades .exports,#grades .g-toolbar,#grades details,#grade-volume,#grades .g-click-help{display:none!important}',
      '#grades .g-open{text-decoration:none}',
      '#grades .g-caption span:first-child::before{content:var(--grade-label);color:#3047ba;font-weight:bold}',
    ].join('\n'),
  })
  await page.evaluate(() => document.fonts.ready)
  for (const [scope, title, file] of [
    ['dialogs', '合成对话', '分级对比'],
    ['pilot', '微博 AI 试标', '微博分级对比'],
  ]) {
    await page.locator('[data-scope-grade="' + scope + '"]').evaluate((b) => b.click())
    await page
      .locator('#grades')
      .evaluate(
        (node, name) => node.style.setProperty('--grade-label', JSON.stringify(name + '　/　')),
        title,
      )
    await page
      .locator('#grades')
      .screenshot({ path: resolve(output, file + '.png'), animations: 'disabled' })
    console.log('已导出', file)
  }
  await gradesStyle.evaluate((s) => s.remove())
  if (!process.argv.includes('--grades')) await exportComparisons()

  async function exportComparisons() {
    await page.goto(new URL('#compare', base).href)
    await page.locator('#benchmark .bench-plot').waitFor({ timeout: 8000 })
    await page.addStyleTag({
      content: [
        '#compare{background:#f4f6fb;padding:32px}',
        '#compare .heading{margin-top:0}',
        '#compare .exports, #compare details, #compare .bench-errors svg, #compare .bench-panel .row > .link, #compare select#bench-scope, #compare .bench-wins svg {display:none!important}',
        '#compare .bench-prevalence{display:none}',
        '#compare .heading h1::before{content:"语境　/　";font-size:18px;color:#364ad8}',
        '#compare .bench-panel .table{overflow:visible}',
        '#compare .bench-plot select{appearance:none;border:none;font-weight:bold;color:#2c407d}',
        '#compare .bench-choices{background:transparent;padding:0}',
        '#compare .bench-choices button{display:none}',
        '#compare .bench-choices button[aria-pressed="true"]{display:block;padding:0;background:transparent;box-shadow:none;font-size:16px}',
      ].join('\n'),
    })
    await page.evaluate(() => document.fonts.ready)
    await page
      .locator('#compare')
      .screenshot({ path: resolve(output, '腾讯云对比.png'), animations: 'disabled' })
    console.log('已导出 腾讯云对比')
    await page.goto(new URL('#chart', base).href)
    await page.addStyleTag({
      content: [
        '#chart {padding:32px;background:#f4f6fb}',
        '#chart .exports, #chart .source-jumps, #chart .ds-gotos, #chart .tools, #chart .dataset-row > div, #chart .takeaway a, #sets, #chart details {display:none!important}',
        '#chart .heading {margin-top:0} #chart .table {overflow:visible}',
        '#chart .heading h1::before{content:"语境　/　";font-size:18px;color:#364ad8}',
        '*{transition:none!important;animation:none!important}',
      ].join('\n'),
    })
    if (!process.argv.includes('--current'))
      for (const [route, filename, marker] of [
        ['chart', '训练对比', '真实微博互动'],
        ['real', '真实验收', '公开数据 · 1,351 条'],
        ['variants', '规避测试', '固定标签的配对测试'],
        ['cpu', '部署实测', '4 核 8 GB'],
      ]) {
        if (route === 'variants')
          await page.locator('#sets [data-id="variants"]').evaluate((b) => b.click())
        else await page.goto(new URL('#' + route, base).href)
        await page
          .locator('#graphs')
          .getByText(marker, { exact: false })
          .first()
          .waitFor({ timeout: 6000 })
        await page.evaluate(() => document.fonts.ready)
        await page
          .locator('#chart')
          .screenshot({ path: resolve(output, filename + '.png'), animations: 'disabled' })
        console.log('已导出', filename)
      }
  }
} finally {
  await browser.close()
}
