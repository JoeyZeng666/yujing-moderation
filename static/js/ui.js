const el = (id) => document.getElementById(id)
const offline = Boolean(window.SNAPSHOT)
const cats = ['涉政', '色情', '骚扰', '诈骗']
const grades = {
  P0: '紧急风险',
  P1: '明确风险',
  P2: '轻度或疑似风险',
  NONE: '未见风险',
  UNKNOWN: '信息不足',
  RELATED: '仅相关',
}
const colors = { P0: '#ff7587', P1: '#ffad75', P2: '#fed16c', NONE: '#6ee4bc', UNKNOWN: '#bdb9ff' }
const paints = { P0: '#ec486d', P1: '#ef8748', P2: '#dfad26' }
const esc = (s) =>
  String(s).replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  )
const paths = {
  arrow: 'M4 12h16m-6-6 6 6-6 6',
  book: 'M12 6v15m0-15C9 4 5 4 2 5v14c3-1 7-1 10 2 3-3 7-3 10-2V5c-3-1-7-1-10 1Z',
  trash: 'M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15m-9 4v7m4-7v7',
  down: 'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
  lock: 'M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3m-4 4v3',
  涉政: 'm2 9 10-6 10 6H2Zm3 3v6m5-6v6m4-6v6m5-6v6M2 21h20',
  色情: 'M12 21 3.5 12.4A5.6 5.6 0 0 1 12 5.2a5.6 5.6 0 0 1 8.5 7.2L12 21Z',
  骚扰: 'M5 4h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H9l-5 4v-4a2 2 0 0 1-1-2V6a2 2 0 0 1 2-2Zm7 4v4m0 3v.1',
  诈骗: 'M3 7h16a2 2 0 0 1 2 2v10H5a2 2 0 0 1-2-2V7c0-1 .5-2 2-2l12-2v4m4 4h-6v4h6',
  check: 'm4 12 5 5L20 6',
  json: 'M8 4H6v6l-3 2 3 2v6h2m8-16h2v6l3 2-3 2v6h-2',
  search: 'M17 17l5 5M19 10.5A8.5 8.5 0 1 1 2 10.5a8.5 8.5 0 1 1 17 0',
  refresh: 'M20 10a8 8 0 1 0 0 5m0-12v7h-7',
}
function icon(name, n = 17) {
  return (
    '<svg aria-hidden="true" width="' +
    n +
    '" height="' +
    n +
    '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="' +
    paths[name] +
    '"/></svg>'
  )
}
document
  .querySelectorAll('[data-icon]')
  .forEach((node) => (node.innerHTML = icon(node.dataset.icon)))
function tag(key, long = false) {
  return (
    '<span class="tag ' +
    (key || '') +
    '">' +
    (key ? (long || !key.startsWith('P') ? grades[key] : key) : '无关') +
    '</span>'
  )
}
function dialog(title, html) {
  el('dialog-title').textContent = title
  el('dialog-body').innerHTML = html
  el('dialog').showModal()
}
el('close').onclick = () => el('dialog').close()
el('show-rules').onclick = () =>
  dialog(
    '如何理解风险等级',
    '<p>结合上文判断当前发言，取最严重的一级。分级对比中，P0 为拦截候选，P1 建议人工复核，P2 与未见风险都归入其余。信息不足会单独标明。仅展示判断。</p>' +
      [
        ['P0', '可能正在发生严重伤害，比如迫在眉睫的人身威胁。'],
        ['P1', '有明确的风险行为，比如对方拒绝后仍纠缠。'],
        ['P2', '有可疑迹象或轻微越界，严重性有限。'],
        ['NONE', '未识别到风险行为，仍可能涉及相关话题。'],
        ['UNKNOWN', '缺少必要上文，或指代、意愿存在明显歧义。'],
      ]
        .map(([k, s]) => '<div class="rule">' + tag(k) + '<span>' + s + '</span></div>')
        .join('') +
      '<p>风险分是该类 P0、P1、P2 三个选项的模型分数之和。达到 50% 时，在这三个选项中选分数最高的一级。分数高低与严重程度是两件事。</p><p>涉政包括公共事务讨论。普通评论不自动判为风险，冒充机关发布假通知属于当前实验的风险范围。模型无法核验真实身份和外部事实。请勿据此处罚他人。</p>',
  )
function pct(n) {
  return (n * 100).toFixed(1) + '%'
}
const pp = (a, b) => (b - a > 0.00049 ? '+' : '') + ((b - a) * 100).toFixed(1)
function chartRow(label, x, y, reverse = false) {
  const zero = Math.abs(x - y) < 0.0005
  const diff = zero ? '' : y > x !== reverse ? 'up' : 'bad'
  const metric = (a, on) =>
    '<div class="barval"><div class="rail"><i style="--val:' +
    pct(a) +
    ';--paint:' +
    (on ? '#4057d9' : '#b2bed6') +
    '"></i></div><b class="' +
    (on ? 'new' : '') +
    '">' +
    pct(a) +
    '</b></div>'
  return (
    '<div class="columns"><div class="cname">' +
    label +
    '</div>' +
    metric(x, false) +
    '<div class="delta ' +
    diff +
    '">' +
    pp(x, y) +
    '</div>' +
    metric(y, true) +
    '</div>'
  )
}
export const liveEnabled =
  !offline && document.querySelector('meta[name="yujing-mode"]').content !== 'report'
export const selection = { active: 'chart' }
export { el, offline, cats, grades, colors, paints, esc, icon, tag, dialog, pct, pp, chartRow }
