// Probe the six illustrative pairs through the real loopback API. No fixture outputs.
const assert = require('node:assert/strict')
const base = process.env.LOCAL_URL || 'http://127.0.0.1:8766/'
;(async () => {
  const { prompts: scenes } = await import('../static/js/scenarios.js')
  for (const scene of scenes) {
    const messages = scene.msgs
    const key = {
      互动边界: '骚扰',
      转账请求: '诈骗',
      成人内容: '色情',
      公共信息: '涉政',
      线下接触: '骚扰',
      连续邀约: '骚扰',
    }[scene.tab]
    assert.equal(messages.length, scene.ctx.length)
    assert.equal(new Set(messages.map((text) => text.split('\n').at(-1))).size, 1)
    for (const [j, text] of messages.entries()) {
      const res = await fetch(base + 'api/judge', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text }),
      })
      assert.equal(res.status, 200)
      const d = await res.json()
      assert.ok(d.before && d.after)
      const stat = (key2) => [d[key2].overall_level, d[key2].categories[key].risk_score].join(' ')
      console.log(
        scene.tab,
        scene.ctx[j],
        key,
        'before',
        stat('before'),
        'after',
        stat('after'),
        d.total_ms,
        'ms',
      )
    }
  }
})().catch((e) => {
  console.error(e)
  process.exitCode = 1
})
