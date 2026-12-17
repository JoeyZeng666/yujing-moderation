import { el, esc, icon } from './ui.js'
import { paint } from './comparison.js'
import { prompts } from './scenarios.js'
import { cloudResult } from './tencent.js'

let ready = false,
  revision = 0,
  running = false,
  cloudReady = false,
  localResult = null,
  cloudData = null,
  sent = false,
  chosen = 0,
  part = 1
const input = el('text'),
  run = el('run'),
  cloud = el('run-cloud')
function chars() {
  return input.value
    .split(/\r?\n/)
    .map((x) => x.trim())
    .filter(Boolean)
}
function updateRun() {
  const rows = chars(),
    n = Array.from(rows.join('')).length
  el('count').textContent = n + ' / 360'
  el('turnHint').textContent =
    rows.length > 1
      ? rows.length + ' 条消息 · 保留对话上下文'
      : '单句可直接输入，多轮请用「昵称：消息」分行'
  run.disabled = !ready || running || !rows.length || n > 360 || rows.length > 14
  run.innerHTML = running ? '正在判断…' : !ready ? '等待服务' : '仅本机判断 ' + icon('arrow')
  cloud.disabled = !cloudReady || run.disabled || sent
  cloud.textContent = sent ? '本段已发送' : '发送到腾讯云对比'
  if (n > 360 || rows.length > 14) alertBox('最多 14 条消息、360 字，请缩短后再试。')
}
function alertBox(s) {
  el('error').hidden = !s
  el('error').textContent = s || ''
}
async function api(path, body) {
  const r = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(180000),
  })
  const d = await r.json()
  if (!r.ok) throw Error(d.error || '请求未完成。')
  return d
}
function friendly(e) {
  return e instanceof TypeError ? '连接本地服务失败，请重新启动演示。' : e.message
}
function invalidate() {
  revision++
  alertBox('')
  localResult = null
  cloudData = null
  sent = false
  cloudResult(null)
  paint(null)
  updateRun()
}
function controls() {
  el('choices').innerHTML = prompts
    .map(
      (x, i) =>
        '<button class="' +
        (chosen === i && part !== -1 ? 'selected' : '') +
        '" data-tab="' +
        i +
        '">' +
        x.tab +
        '</button>',
    )
    .join('')
  el('variants').innerHTML = prompts[chosen].ctx
    .map(
      (x, i) =>
        '<button class="' +
        (i === part ? 'selected' : '') +
        '" data-ctx="' +
        i +
        '">' +
        x +
        '</button>',
    )
    .join('')
}
function setExample(i, j) {
  chosen = i
  part = j
  input.value = prompts[i].msgs[j]
  controls()
  invalidate()
}
el('choices').onclick = (e) => {
  if (e.target.dataset.tab !== undefined) setExample(+e.target.dataset.tab, 1)
}
el('variants').onclick = (e) => {
  if (e.target.dataset.ctx !== undefined) setExample(chosen, +e.target.dataset.ctx)
}
el('clear').onclick = () => {
  input.value = ''
  part = -1
  controls()
  invalidate()
  input.focus()
}
input.oninput = () => {
  part = -1
  controls()
  invalidate()
}
input.onkeydown = (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
    e.preventDefault()
    run.click()
  }
}
async function judge(withCloud = false) {
  if (run.disabled || (withCloud && cloud.disabled)) return
  const n = ++revision
  const text = input.value
  running = true
  sent ||= withCloud
  alertBox('')
  updateRun()
  const jobs = []
  if (withCloud) {
    cloudResult(null, '正在请求腾讯云…')
    jobs.push(
      api('/api/tencent', { text, confirm: true })
        .then((data) => {
          if (n !== revision) return
          cloudData = data
          cloudResult(data)
          if (localResult) paint(localResult, false, cloudData)
        })
        .catch((e) => {
          if (n !== revision) return
          sent = false
          cloudResult(null, friendly(e))
        }),
    )
  }
  if (!withCloud || !localResult) {
    paint(null, true)
    jobs.push(
      api('/api/judge', { text })
        .then((d) => {
          if (n !== revision) return
          localResult = d
          el('state').innerHTML = '<i></i>' + esc(d.model) + ' · 本机'
          paint(d, false, cloudData)
        })
        .catch((e) => {
          if (n !== revision) return
          localResult = null
          paint(null)
          alertBox(friendly(e))
        }),
    )
  }
  await Promise.allSettled(jobs)
  running = false
  updateRun()
}
run.onclick = () => judge(false)
cloud.onclick = () => judge(true)
async function status() {
  try {
    const r = await fetch('/api/status', { signal: AbortSignal.timeout(5000) })
    const d = await r.json()
    ready = d.ready
    if (d.benchmark)
      el('live-note').textContent =
        '本机对比使用原始 Kev 和本轮选出的 ' + d.model + '。只有点击云端对比才会发送文本。'
    else if (d.benchmark === null)
      el('live-note').textContent = '当前只安装了旧版 Kev 权重。本轮结果可在评测对比页查看。'
    cloudReady = d.tencent
    el('cloud-hint').textContent = cloudReady
      ? '云端对比会发送上方整段文本，可能计费。请先去除个人信息。'
      : '腾讯云未配置。请在本机配置凭据并安装 SDK 后重启服务。'
    el('state').className = 'health ' + (ready ? 'ready' : d.error ? 'failed' : '')
    el('state').innerHTML =
      '<i></i>' +
      (ready
        ? esc(d.model) + (d.loaded ? ' · 本机' : ' · 待命')
        : d.error
          ? '加载失败'
          : '正在加载模型')
    updateRun()
    if (d.error) {
      alertBox('模型启动失败，请检查启动窗口中的提示。')
      return
    }
    if (!ready) {
      setTimeout(status, 1200)
    }
  } catch {
    el('state').className = 'health failed'
    el('state').innerHTML = '<i></i>暂未连接'
    setTimeout(status, 3500)
  }
}

export function mountLive() {
  setExample(0, 1)
  status()
}
export function loadConversation(turns) {
  input.value = turns.join('\n')
  part = -1
  controls()
  invalidate()
  location.hash = 'live'
}
