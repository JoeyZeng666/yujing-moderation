// Playwright network boundary. Never forward a POST, even to a configured live service.
const assert = require('node:assert/strict')
const { chromium } = require('playwright')
const base = new URL(process.env.LOCAL_URL || 'http://127.0.0.1:8766/')
assert.ok(['localhost', '127.0.0.1'].includes(base.hostname))
const channel =
  process.env.BROWSER_CHANNEL || (process.platform === 'win32' ? 'msedge' : 'chromium')

async function check(page) {
  const requests = [],
    failures = []
  let answer = 'Pass'
  const response = {
    model: 'fixture',
    total_ms: 120,
    before: { overall_level: 'NONE', categories: {} },
    after: { overall_level: 'NONE', categories: {} },
  }
  for (const stage of [response.before, response.after]) {
    for (const c of ['涉政', '色情', '骚扰', '诈骗']) stage.categories[c] = { risk_score: 0 }
  }
  page.setDefaultTimeout(6000)
  page.on('pageerror', (e) => failures.push(e.message))
  await page.route('**/*', async (r) => {
    const req = r.request(),
      url = new URL(req.url())
    if (url.origin !== base.origin) {
      failures.push('external request')
      return r.abort()
    }
    if (req.method() === 'GET') {
      if (url.pathname === '/api/status') {
        return r.fulfill({ json: { model: 'fixture', ready: true, tencent: true } })
      }
      return r.continue()
    }
    if (req.method() === 'POST' && ['/api/judge', '/api/tencent'].includes(url.pathname)) {
      requests.push({ path: url.pathname, body: req.postDataJSON() })
      if (url.pathname === '/api/judge') return r.fulfill({ json: response })
      if (answer === 'error') return r.fulfill({ status: 502, json: { error: '模拟失败' } })
      return r.fulfill({
        json: {
          suggestion: answer,
          label: 'Normal',
          score: 0,
          details: [],
          elapsed_ms: 90,
          region: 'ap-guangzhou',
          request_id: 'fixture-one',
        },
      })
    }
    failures.push(url.pathname)
    return r.abort()
  })
  const cloud = page.locator('#run-cloud'),
    input = page.locator('#text')
  const has = (selector, text) => page.locator(selector).filter({ hasText: text }).first().waitFor()
  const sent = () => requests.map((x) => x.path)
  await page.goto(base.href)
  await input.waitFor()
  await page.locator('[data-tab="1"]').click()
  const text = '甲：在吗？\n乙：在的。'
  await input.fill(text)
  await page.locator('#run:enabled').waitFor()
  assert.deepEqual(sent(), [])
  await input.press('Control+Enter')
  await page.locator('#json:enabled').waitFor()
  assert.deepEqual(sent(), ['/api/judge'])
  await cloud.click()
  await has('#cloud-result', '通过')
  assert.deepEqual(requests, [
    { path: '/api/judge', body: { text } },
    { path: '/api/tencent', body: { text, confirm: true } },
  ])
  assert.equal(await cloud.isDisabled(), true)
  await page.locator('#json').click()
  const result = JSON.parse(await page.locator('#payload').textContent())
  assert.equal(result.tencent.request_id, 'fixture-one')
  assert.equal(result.tencent.score, 0)
  assert.equal(result.after.overall_level, 'NONE')
  assert.ok(!JSON.stringify(result).includes('在吗'))
  await page.keyboard.press('Escape')
  await input.fill('再见。')
  await has('#cloud-result', '尚未发送')
  assert.equal(await page.locator('#json').isDisabled(), true)
  answer = 'error'
  await cloud.click()
  await has('#cloud-result', '模拟失败')
  await page.locator('#run-cloud:enabled').waitFor()
  assert.deepEqual(sent().slice(2).sort(), ['/api/judge', '/api/tencent'])
  await page.locator('#json').click()
  assert.ok(!Object.hasOwn(JSON.parse(await page.locator('#payload').textContent()), 'tencent'))
  await page.keyboard.press('Escape')
  await input.fill('好'.repeat(361))
  assert.equal(await cloud.isDisabled(), true)
  await input.fill('下一次。')
  answer = 'Pass'
  await cloud.click()
  await has('#cloud-result', '通过')
  await page.locator('#json:enabled').waitFor()
  await page.locator('#json').click()
  assert.equal(JSON.parse(await page.locator('#payload').textContent()).tencent.score, 0)
  await page.keyboard.press('Escape')
  for (const width of [1366, 390]) {
    await page.setViewportSize({ width, height: 840 })
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth))
  }
  assert.equal(requests.length, 6)
  assert.deepEqual(failures, [])
}

;(async () => {
  const browser = await chromium.launch({ channel, headless: true })
  try {
    const page = await browser.newPage({ serviceWorkers: 'block' })
    await check(page)
    console.log('云端对比交互通过。所有提交均已模拟。')
  } finally {
    await browser.close()
  }
})().catch((e) => {
  console.error(e)
  process.exitCode = 1
})
