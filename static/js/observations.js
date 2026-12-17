import { esc, cats, grades, pct } from './ui.js'

const use = {
  train: '正式训练',
  excluded: '未进入正式训练',
  threshold: '用于选阈值',
  rank: '用于验证排名',
  primary: '主测试',
  uniform: '统一脱敏复算',
  supplement: '补充检查',
  diagnostic: '格式偏差诊断，未参与选模',
}
const reasons = {
  full: '四类风险、话题及等级均有标注',
  abuse_binary: '只监督骚扰风险，不补猜其他类别和 P 级',
  rights_and_scope: '使用条件和任务范围不适合本轮训练',
  call_format: '通话过短或格式不完整',
  low_information: '可用内容不足，整组排除',
  protected_same_reply: '当前发言与保留集重复，整组排除',
  protected_shared_group: '组号与保留集重复，整组排除',
  format_bias: '通话的格式会暴露标签，只用于早期探索',
}
const decisions = { Pass: '通过', Block: '建议拦截', Review: '建议复核' }
const comparisons = {
  cloud_fn: '腾讯云漏报',
  cloud_fp: '腾讯云误报',
  local_fn: '本机漏报',
  local_fp: '本机误报',
  local_win: '仅本机判对',
  cloud_win: '仅腾讯云判对',
  both_error: '两方都错',
  differ: '云端与本机不同',
}
const scopes = {
  primary: '主测试',
  social: '仅微博',
  uniform: '统一脱敏',
  bully: '欺凌评论',
  reply: '原帖与回复',
  web: '网页招揽',
  uniform_web: '网页统一脱敏',
  fraud: '诈骗短信',
  politics: '公共议题',
}
function options(key, pick) {
  const scores = pick('compare', '本轮判断', comparisons)
  switch (key) {
    case 'holdout':
      return pick('scope', '评测范围', scopes) + scores
    case 'nexttrain':
    case 'train':
      return pick('compare', '本轮用途', { train: use.train, excluded: use.excluded })
    case 'dev':
    case 'nextdev':
      return (
        (key === 'nextdev' ? pick('scope', '验证范围', { ranked_sources: '评论与互动' }) : '') +
        pick('compare', '验证用途与判断', {
          threshold: use.threshold,
          rank: use.rank,
          ...(key === 'nextdev' ? { diagnostic: '仅作诊断' } : {}),
          ...comparisons,
        })
      )
    case 'real':
      return pick('scope', '评测范围', { v1real: '历史微博' }) + scores
    case 'test':
    case 'variants':
      return scores
    case 'special':
      return pick('compare', '本轮判断', { differ: comparisons.differ })
    default:
      return ''
  }
}

function correctness(truth, alert) {
  if (truth == null) return ''
  if (truth === alert) return '<span class="v2-good">判对</span>'
  return `<span class="v2-wrong">${truth ? '漏报' : '误报'}</span>`
}
function local(v, stage) {
  const a = v[stage]
  const tags = Object.entries(a.flags)
    .map(([k, g]) => esc(k + ' ' + g))
    .join('、')
  const scores = cats.map((k, i) => k + ' ' + pct(a.scores[i])).join('　')
  return `<div class="ds-pred"><div><strong>${stage === 'before' ? '原始 Kev' : '训练后'}</strong>${correctness(v.truth, Boolean(tags))}</div><span>${tags || esc(grades[a.level])}</span><small>${scores}</small></div>`
}
function receipt(v) {
  const t = v.tencent
  return `<div class="ds-receipt">
  <h3>本轮对比 · ${esc(use[v.purpose])}</h3>
  <p class="small">${v.truth == null ? '本条缺少可比较的风险标注，仅显示提示结果。' : '对照标注为' + (v.truth ? '有风险' : '无风险') + '。按任一类别提示风险计算。'}</p>
  ${local(v, 'before')}
  <div class="ds-pred"><div><strong>腾讯云</strong>${correctness(v.truth, t.suggestion !== 'Pass')}</div>
   <span>${esc(decisions[t.suggestion])} · ${esc(t.suggestion)}</span><small>${esc([t.label, t.sub_label].filter(Boolean).join(' / '))}</small></div>
  ${local(v, 'after')}
  </div>`
}
function observation(row) {
  const v = row.v2
  if (!v) return ''
  if (v.reason)
    return `<div class="ds-usage ${v.purpose}"><b>${esc(use[v.purpose])}</b>　${esc(reasons[v.reason] || '已记录筛选理由')}</div>`
  if (!row.uniform) return receipt(v)
  const uniform = ['uniform', 'uniform_web'].includes(document.getElementById('ds-scope')?.value)
  return (
    receipt(uniform ? row.uniform : v) +
    `<div class="ds-receipt"><details><summary>${uniform ? '查看原始处理' : '查看统一脱敏'}的判断</summary>${receipt(uniform ? v : row.uniform)}</details><p class="small v2-caution">上方展示 Excel 中的原始脱敏文本。复算使用相同来源编号，统一处理括号、数字和占位符。</p></div>`
  )
}
export { observation, options }
