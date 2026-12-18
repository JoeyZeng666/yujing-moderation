export const $ = (id) => document.getElementById(id)
export const num = (n) => n.toLocaleString('zh-CN')
export const pct = (n, p = 1) => (n == null ? '—' : (n * 100).toFixed(p) + '%')
export const esc = (s) =>
  String(s ?? '').replace(
    /[&<>"']/g,
    (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch],
  )
export const level = (g) =>
  ({
    NONE: '无风险',
    UNKNOWN: '信息不足',
    RELATED: '相关正常',
    Block: '拦截',
    Review: '复核',
    Pass: '通过',
  })[g] ?? g
export const grade = (g) =>
  `<span class="badge ${['P0', 'P1', 'P2', 'NONE', 'UNKNOWN'].includes(g) ? g : ''}">${esc(level(g))}</span>`
export const stages = ['before', 'after']
export const labels = { before: '训练前', after: '训练后', tencent: '腾讯云' }
export const state = { policy: 'dev', report: null, tab: 'results' }
export const mode = () => state.report.modes[state.policy]
export async function api(path, opts = {}) {
  const res = await fetch('/api/' + path, opts)
  let data
  try {
    data = await res.json()
  } catch {
    throw new Error('无法读取本机服务返回的内容。')
  }
  if (!res.ok) throw new Error(data.error || '请求失败，请重试。')
  return data
}
const icons = {
  chart: 'M3 3v18h18M8 16v-5m5 5V5m5 11V9',
  spark: 'M10 4l2.3 6.7L19 13l-6.7 2.3L10 22l-2.3-6.7L1 13l6.7-2.3zM19 2v6m-3-3h6',
  database: 'M4 6a8 3.5 0 1 0 16 0A8 3.5 0 1 0 4 6M4 6v12a8 3.5 0 1 0 16 0V6M4 12a8 3.5 0 1 0 16 0',
  play: 'M6 4l13 8-13 8z',
  search: 'M3 10.5a7.5 7.5 0 1 0 15 0a7.5 7.5 0 1 0-15 0M16 16l5 5',
  info: 'M2 12a10 10 0 1 0 20 0a10 10 0 1 0-20 0M12 11v5m0-9v.3',
  left: 'M15 6l-6 6 6 6',
  right: 'M9 6l6 6-6 6',
  arrow: 'M4 12h16m-6-6 6 6-6 6',
  chat: 'M5 4h14q2 0 2 2v10q0 2-2 2H9l-6 4V6q0-2 2-2M8 9h8m-8 4h5',
  stack: 'M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5',
  bulb: 'M9 18c0-5-4-4-4-9a7 7 0 1 1 14 0c0 5-4 4-4 9zM10 22h4',
  check: 'M4 12l5 5L20 6',
}
export const icon = (k) =>
  `<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${icons[k]}"/></svg>`
export function problem(msg) {
  $('notice').hidden = !msg
  $('notice').textContent = msg || ''
}
