// Browser checks use recorded results only. Every POST is intercepted and rejected.
const assert = require('node:assert/strict')
const { chromium } = require('playwright')
const { pathToFileURL } = require('node:url')
const { resolve } = require('node:path')
const offline = process.env.OFFLINE === '1'
const base = offline
  ? pathToFileURL(resolve('results/评测报告.html'))
  : new URL(process.env.LOCAL_URL || 'http://127.0.0.1:8767/')
const channel =
  process.env.BROWSER_CHANNEL || (process.platform === 'win32' ? 'msedge' : 'chromium')
const failures = []
async function exercise(page) {
  page.setDefaultTimeout(5500)
  page.on('pageerror', (e) => failures.push(e.message))
  page.on('response', (r) => {
    if (r.status() >= 400) failures.push(r.status() + ' ' + r.url())
  })
  await page.route('**/*', (r) => {
    const req = r.request()
    if (req.method() === 'GET' && new URL(req.url()).origin === base.origin) return r.continue()
    failures.push(req.method() + ' ' + req.url())
    return r.abort()
  })
  const el = (s) => page.locator(s)
  const goto = async (name) => {
    await page.goto(new URL('#' + name, base).href)
  }
  const has = async (s, t) => {
    await el(s).filter({ hasText: t }).first().waitFor()
  }
  const count = async (n) => {
    await has('#ds-count', new RegExp('/ ' + n + ' 条$'))
  }
  const click = async (s) => el(s).first().click()
  const split = async (k, n) => {
    await click('[data-split="' + k + '"]')
    await count(n)
  }
  await goto('chart')
  await has('#graphs', '51.6%')
  await has('#graphs', '89.1%')
  const text = await el('main').innerText()
  assert.doesNotMatch(text, /末句|增强版|初版|训练后（/)
  if (!offline) {
    await click('button[data-real]')
    await count(180)
    assert.equal(await el('#ds-result').inputValue(), 'fn')
    await goto('chart')
    await click('button[data-filter="fp"]')
    await count(8)
    await goto('sample')
    await has('#draw-count', '第 1 / 252 组')
    assert.equal(await el('.sample-card').count(), 10)
    assert.equal(await el('.sample-card details[open]').count(), 0)
    const first = await el('.sample-card details').allTextContents()
    assert.ok(first[0].includes('chifraud-0111375'))
    await click('#reveal')
    assert.equal(await el('.sample-card details[open]').count(), 10)
    await el('[data-note="0"]').fill('建议补充上文')
    await page.evaluate(() =>
      Object.defineProperty(navigator, 'clipboard', {
        value: {
          writeText: async (text) => {
            window.testNotes = text
          },
        },
        configurable: true,
      }),
    )
    await click('#save-notes')
    const notes = await page.evaluate(() => window.testNotes)
    assert.match(notes, /chifraud-0111375\t建议补充上文/)
    await click('#draw-next')
    await has('#draw-count', '第 2 /')
    assert.ok((await el('.sample-card details').allTextContents()).every((x) => !first.includes(x)))
    await click('#draw-prev')
    await has('#draw-count', '第 1 /')
    assert.equal(await el('[data-note="0"]').inputValue(), '建议补充上文')
    await el('#draw-pool').selectOption('conversation')
    await has('#draw-count', '第 1 / 40 组')
    assert.equal(await el('.sample-card small').filter({ hasText: '2 条消息' }).count(), 10)
  }
  await goto('compare')
  await has('#benchmark', '1,898')
  assert.equal(await el('.bench-bar').count(), 3)
  await el('#bench-metric').selectOption('recall')
  await has('.bench-delta', '召回率')
  await click('[data-scope="social"]')
  await has('.bench-plot', '1,398')
  await el('#bench-scope').selectOption('uniform_web')
  await has('.bench-plot', '500')
  await click('[data-scope="primary"]')
  await click('summary:has-text("每万条")')
  const firstEstimate = await el('#traffic-results').innerText()
  await el('#bench-rate').selectOption('0.05')
  assert.notEqual(await el('#traffic-results').innerText(), firstEstimate)
  if (!offline) {
    const total = Number((await el('[data-error="local_fp"]').innerText()).replace(/[^\d]/g, ''))
    await click('[data-error="local_fp"]')
    await count(total)
    await has('#ds-detail', '本轮对比')
    await has('#ds-detail', '误报')
    assert.equal(await el('#ds-scope').inputValue(), 'primary')
    assert.equal(await el('#ds-compare').inputValue(), 'local_fp')
    await goto('compare')
    await el('#bench-scope').selectOption('uniform')
    await click('[data-error=""]')
    await count(1898)
    await el('#ds-part').selectOption('chifraud')
    await count(500)
    await has('#ds-detail', '统一脱敏复算')
  }
  await goto('grades')
  await has('.g-caption', '492 条')
  await has('.g-score.after', '412 / 492')
  await has('.g-score.tencent', '259 / 492')
  await has('#grade-volume', '1,151')
  await el('#grade-public').selectOption('primary')
  await has('#grade-volume', '1,539')
  await el('#grade-omit').check()
  await has('.g-caption', '460 条')
  await el('#grade-omit').uncheck()
  await click('[data-scope-grade="pilot"]')
  await has('.g-score.after', '215 / 295')
  await has('[data-grade="P0"] .g-foot', '无法计算')
  await click('[data-scope-grade="variants"]')
  await has('.g-score.after', '371 / 400')
  await click('[data-scope-grade="dialogs"]')
  await click('#grades summary:has-text("误报率")')
  await has('#grades .g-details', '3.4%')
  if (!offline) {
    await click('[data-grade="P0"] [data-kind="extra"][data-sys="after"]')
    await has('.g-pager', '共 16 条')
    assert.equal(await el('.g-example').count(), 10)
    await click('.g-pager [data-page="2"]')
    await has('.g-pager', '第 2 / 2 页')
    assert.equal(await el('.g-example').count(), 6)
    await click('#close')
    await click('[data-kind="cell"][data-sys="after"][data-level="P0"][data-col="P1"]')
    await has('.g-pager', '共 2 条')
    await click('#close')
    if (await el('#grade-blind').isVisible()) {
      await click('#grade-blind')
      await el('#grade-done').waitFor()
      assert.equal(await el('.g-votes').count(), 10)
      assert.equal(await el('.g-result').count(), 0)
      await click('[data-position="1"][data-vote="0"]')
      await click('[data-position="2"][data-vote="2"]')
      await click('[data-position="3"][data-vote="u"]')
      await has('#grade-done', '已判断 3 条')
      await click('#grade-mine')
      await has('.g-caption', '对比 2 条')
      await el('#grade-omit').check()
      await has('.g-caption', '对比 1 条')
      await el('#grade-omit').uncheck()
      await click('[data-scope-grade="dialogs"]')
    }
  } else {
    assert.equal(await el('#grades .g-open').count(), 0)
    assert.equal(await el('#grade-blind').isVisible(), false)
  }
  await goto('train')
  await count(11783)
  if (!offline) {
    await el('#ds-compare').selectOption('train')
    await count(5783)
    await has('#ds-detail', '正式训练')
    await el('#ds-compare').selectOption('excluded')
    await count(6000)
    await has('#ds-detail', '未进入正式训练')
  }
  await split('train', 3772)
  await goto('validation')
  await count(1239)
  await has('#dataset-caption', '误报和漏报')
  await split('dev', 514)
  await goto('test')
  await count(2511)
  assert.equal(await el('#ds-list button').count(), 20)
  assert.equal(await el('#ds-load').count(), 0)
  await click('#ds-next')
  await has('#ds-count', '21–40')
  await el('#ds-page').fill('126')
  await el('#ds-page').press('Enter')
  await has('#ds-count', '2501–2511')
  assert.equal(await el('#ds-list button').count(), 11)
  await click('#auditInfo')
  await has('#dialog-body', '质检')
  await click('#close')
  await click('#sources')
  await has('#dialog-body', 'SCCD')
  await click('#close')
  if (!offline) {
    await el('#ds-length').selectOption('many')
    await count(398)
    await el('#ds-label').selectOption('间接攻击')
    await el('#ds-table:not([aria-busy])').waitFor()
    assert.match(await el('#ds-detail').innerText(), /间接攻击/)
    await click('#ds-reset')
    await count(2511)
  }
  await split('real', 1351)
  await split('test', 512)
  await goto('slang')
  await count(1194)
  if (!offline) {
    await el('#ds-pattern').selectOption({ index: 1 })
    await el('#ds-table:not([aria-busy])').waitFor()
    assert.ok(await el('#ds-list button').count())
  }
  await split('variants', 400)
  await goto('cases')
  await has('#nCases', '180 条')
  await el('#pick').waitFor()
  for (const [key, amount] of [
    ['fp', 8],
    ['fn', 12],
    ['all', 180],
  ]) {
    await el('#slice').selectOption(key)
    await has('#nCases', amount + ' 条')
    await el('#next').waitFor()
  }
  await goto('real')
  await has('#graphs', '1,351')
  await click('#sets [data-id="variants"]')
  await has('#graphs', '固定标签的配对测试')
  await goto('cpu')
  await has('#graphs', '4 核 8 GB')
  const routes = [
    'compare',
    'grades',
    'chart',
    'cpu',
    'real',
    'test',
    'train',
    'validation',
    'slang',
    'cases',
  ]
  if (!offline) routes.push('sample')
  if (await el('#nav-live').isVisible()) routes.push('live')
  for (const width of [320, 390, 768, 1350]) {
    await page.setViewportSize({ width, height: 800 })
    for (const name of routes) {
      await goto(name)
      const selector =
        {
          train: '#ds-list',
          validation: '#ds-list',
          slang: '#ds-list',
          test: '#ds-list',
          cases: '#pick',
          live: '#text',
          sample: '.sample-card',
          chart: '.highlights',
          compare: '.bench-plot',
          grades: '.g-card',
        }[name] || '#graphs .chart-version'
      await el(selector).first().waitFor()
      await page.evaluate(
        () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
      )
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - window.innerWidth,
      )
      if (overflow > 2) failures.push(name + ' ' + width + ' overflow ' + overflow)
    }
  }
  assert.deepEqual(failures, [])
  console.log(
    '已核验分页、数据来源、对比、回放及响应式布局',
    offline ? '离线报告' : '本地服务与抽查',
  )
}
;(async () => {
  const browser = await chromium.launch({ headless: true, channel })
  try {
    await exercise(await browser.newPage())
  } finally {
    await browser.close()
  }
})().catch((e) => {
  console.error(e, failures)
  process.exitCode = 1
})
