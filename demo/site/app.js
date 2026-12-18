import { $, api, icon, mode, state, problem } from './ui.js'
import { renderResults } from './charts.js'
import { initCases, openCases, loadCases } from './cases.js'
import { initQuick, renderJudgement } from './quick.js'

const pages = {
  results: ['训练前后对比', 'Kev 0.8B · 同一批样本，比较原始模型和第 4 轮微调结果'],
  quick: ['快速测试', '输入单句或聊天记录，在本机对比两个版本的判断。'],
  data: ['数据集', '合成对话排在前面。第三方样本提供索引和标注，按页加载。'],
}
function show() {
  const hash = location.hash.slice(1)
  state.tab = Object.hasOwn(pages, hash) ? hash : 'results'
  const [title, subtitle] = pages[state.tab]
  document.title = '语境 · ' + title
  $('title').textContent = title
  $('subtitle').textContent = subtitle
  for (const b of document.querySelectorAll('[data-tab]')) {
    const active = b.dataset.tab === state.tab
    if (active) b.setAttribute('aria-current', 'page')
    else b.removeAttribute('aria-current')
    $(b.dataset.tab).hidden = !active
  }
  problem('')
  render()
  window.scrollTo(0, 0)
}

function render() {
  const { before, after } = mode().cuts
  $('thresholds').innerHTML =
    `<span>训练前 ${before.toFixed(3)}</span><span>训练后 ${after.toFixed(3)}</span>`
  if (state.tab === 'results') renderResults(openCases)
  if (state.tab === 'quick') renderJudgement()
  if (state.tab === 'data') loadCases()
}

async function status() {
  let retry = false
  try {
    const info = await api('status')
    const text = {
      idle: '本机运行',
      loading: '模型加载中',
      ready: info.device === 'cuda' ? '本机 GPU' : '本机 CPU',
      error: '模型加载异常',
    }
    $('status').className = 'device ' + info.state
    $('status').lastElementChild.textContent = text[info.state]
    retry = info.state === 'loading'
  } catch {
    $('status').className = 'device error'
    $('status').lastElementChild.textContent = '服务未连接'
  }
  if (retry) setTimeout(status, 2000)
}

async function start() {
  for (const el of document.querySelectorAll('[data-icon]')) el.outerHTML = icon(el.dataset.icon)
  try {
    state.report = await api('report')
    initCases()
    initQuick()
    $('policy').onclick = (e) => {
      const b = e.target.closest('[data-policy]')
      if (!b || b.dataset.policy === state.policy) return
      state.policy = b.dataset.policy
      for (const el of $('policy').children) el.setAttribute('aria-pressed', b === el)
      render()
    }
    window.addEventListener('hashchange', show)
    window.addEventListener('focus', status)
    $('run').addEventListener('click', () => setTimeout(status, 700))
    show()
    status()
  } catch (e) {
    problem('页面初始化失败，请检查本机服务。' + e.message)
  }
}
start()
