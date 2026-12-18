import { $, api, state, esc, grade, icon, labels, stages, pct } from './ui.js'

const start = '甲：我可以叫你小太阳吗？\n'
const finish = '\n甲：早安，小太阳。'
const decline = '乙：我不喜欢，别再这么叫我了。'
const examples = {
  双方同意: start + '乙：行呀，我挺喜欢这个称呼。' + finish,
  拒绝后继续: start + decline + finish,
  拒绝后停止: start + decline + '\n甲：好，我会叫你的名字。',
  反诈提醒: '甲：有个客服说要退钱，找我要短信验证码。\n乙：不要发给他，先从平台联系官方客服核实。',
  索要验证码:
    '甲：我还没收到退款啊。\n乙：我是退款专员，把刚才收到的短信验证码报给我，马上就能到账。',
  新闻讨论: '甲：今天公布的调休政策你怎么看？\n乙：我想先看看官方原文，群里的截图不完整。',
  成人话题: '甲：有人在群里卖成人影片。\n乙：我已经举报了，大家别点链接。',
}
let outcome = null
let version = 0
let busy = false

export function fill(text) {
  $('message').value = text
  typed()
}
function typed() {
  version++
  outcome = null
  $('quick-error').hidden = true
  const val = $('message').value
  const n = val
    .split(/\r?\n/)
    .map((s) => [...s.trim()].length)
    .reduce((a, b) => a + b, 0)
  $('length').textContent = n + ' / 360 字'
  $('length').classList.toggle('over', n > 360)
  $('run').disabled = busy || !val.trim() || n > 360
  Array.from($('examples').children).forEach((btn) =>
    btn.setAttribute('aria-pressed', examples[btn.textContent] === val),
  )
  renderJudgement()
}

function summary(stage, value) {
  const cats = Object.keys(value.categories).filter((k) => value.categories[k].level)
  return `<div class="verdict ${stage}"><div class="row"><span>${labels[stage]}</span>${grade(value.overall_level)}</div><b>${cats.join('、') || (value.overall_level === 'UNKNOWN' ? '需要更多背景' : '未发现风险')}</b><small>阈值 ${value.cutoff.toFixed(3)} · ${value.inference_ms} ms</small></div>`
}
function detail(c) {
  return `<div class="cat-risk"><span>${c.level ? grade(c.level) : c.related ? '相关正常' : '未检出'}</span><span>${pct(c.risk_score)}</span></div><div class="track"><span style="width:${c.risk_score * 100}%"></span></div>`
}

export function renderJudgement() {
  const target = $('judgement')
  if (!outcome) {
    target.innerHTML = `<div class="row"><h2>判断结果</h2><small>训练前 / 训练后</small></div>
    <div class="waiting"><i class="tile ${busy ? 'busy' : ''}">${icon(busy ? 'spark' : 'chat')}</i>
      <h3>${busy ? '正在用两个版本判断…' : '等待输入'}</h3>
      <p>${busy ? '首次运行需要加载本机模型，请稍候。' : '点击「开始判断」查看四类风险及分级。'}</p></div>`
    return
  }
  const data = outcome[state.policy]
  target.innerHTML = `<div class="row"><h2>判断结果</h2><small>${outcome.device.toUpperCase()} · 两次推理共 ${outcome.elapsed_ms} ms</small></div>
   <div class="verdicts">${stages.map((k) => summary(k, data[k])).join('')}</div>
   <div class="cat-grid cat-head"><span>类别</span><span>训练前 · 风险分</span><span>训练后 · 风险分</span></div>
   ${Object.keys(data.before.categories)
     .map(
       (k) =>
         `<div class="cat-grid"><b>${esc(k)}</b>${stages.map((s) => `<div class="${s}">${detail(data[s].categories[k])}</div>`).join('')}</div>`,
     )
     .join('')}
   <details><summary>展开判断数据 JSON</summary><pre>${esc(JSON.stringify(data, null, 2))}</pre></details>`
}

async function run() {
  if ($('run').disabled) return
  const request = version
  busy = true
  outcome = null
  $('run').disabled = true
  $('quick-error').hidden = true
  renderJudgement()
  try {
    const response = await api('compare', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: $('message').value }),
    })
    if (request === version) outcome = response
  } catch (err) {
    if (request === version) {
      $('quick-error').textContent = err.message
      $('quick-error').hidden = false
    }
  } finally {
    busy = false
    $('run').disabled = !$('message').value.trim() || $('length').classList.contains('over')
    renderJudgement()
    if (outcome && matchMedia('(max-width: 820px)').matches)
      $('judgement').scrollIntoView({ block: 'start' })
  }
}

export function initQuick() {
  for (const [title, text] of Object.entries(examples)) {
    const btn = document.createElement('button')
    btn.textContent = title
    btn.onclick = () => fill(text)
    $('examples').appendChild(btn)
  }
  $('clear-text').onclick = () => {
    fill('')
    $('message').focus()
  }
  $('message').oninput = typed
  $('message').onkeydown = (e) => {
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) run()
  }
  $('run').onclick = run
  fill(examples['拒绝后继续'])
}
