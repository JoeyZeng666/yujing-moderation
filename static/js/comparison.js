import { el, cats, grades, paints, esc, tag, icon, pct, dialog } from './ui.js'

const stages = { before: '训练前', after: '训练后' }
const levelHint = { P0: '拦截候选', P1: '人工复核', P2: '轻微或疑似' }

function explainTopic(topic, a, caption) {
  const item = a.categories[topic]
  const order = ['NONE', 'RELATED', 'P2', 'P1', 'P0'],
    labels = ['无关', '仅相关', '轻度或疑似', '明确风险', '紧急风险']
  const bars = order
    .map((k, i) => {
      const n = item.outcome_scores[k]
      return (
        '<div class="break-row"><span>' +
        (i > 1 ? k + ' ' : '') +
        labels[i] +
        '</span><div class="track"><i style="--val:' +
        pct(n) +
        ';--paint:' +
        (paints[k] || '#7387ef') +
        '"></i></div><b>' +
        pct(n) +
        '</b></div>'
      )
    })
    .join('')
  dialog(
    caption + ' · ' + topic + '风险分',
    '<p>话题相关分 <b>' +
      pct(item.topic_score) +
      '</b>　行为风险分 <b>' +
      pct(item.risk_score) +
      '</b></p>' +
      bars +
      (a.raw_threshold != null && a.raw_threshold !== 0.5
        ? '<p class="small">原始风险分 ' +
          pct(item.raw_risk_score) +
          '，验证集确定的阈值为 ' +
          pct(a.raw_threshold) +
          '。为方便对照，下方判断把阈值换算到 50%，保留三个风险等级的相对比例。</p>'
        : '') +
      '<p class="small">相关分由“仅相关”和三个风险等级相加得到。风险分只加 P0、P1、P2 三项，在达到 50% 时报告其中得分最高的风险等级。显示结果经四舍五入。</p>' +
      '<p class="small">当前发言的语境存疑分为 ' +
      pct(a.uncertainty_score) +
      '，该项独立计算。各项分数均未做真实流量校准。</p>',
  )
}

function jsonView(data, cloud) {
  dialog(
    cloud ? '训练前后与腾讯云 · 判断数据' : '训练前后 · 判断数据',
    '<div class="row json-actions"><span>本段输入的判断结果</span><button id="copy-json" class="subtle">复制 JSON</button></div><pre id="payload"></pre>',
  )
  el('payload').textContent = JSON.stringify(cloud ? { ...data, tencent: cloud } : data, null, 2)
  el('copy-json').onclick = async () => {
    try {
      await navigator.clipboard.writeText(el('payload').textContent)
      el('copy-json').textContent = '已复制'
    } catch {
      el('copy-json').textContent = '请手动复制'
    }
  }
}

function summary(stage, decision, waiting) {
  const grade = decision?.overall_level
  const hits = cats.filter((c) => decision?.categories[c].level)
  const title = grade
    ? levelHint[grade]
      ? grade + ' ' + levelHint[grade]
      : grades[grade]
    : waiting
      ? '判断中…'
      : '等待判断'
  const note = !decision
    ? ''
    : hits.length
      ? hits.join(' · ')
      : grade === 'UNKNOWN'
        ? '需要更多信息'
        : '未见风险行为'
  return (
    '<div class="stage ' +
    stage +
    '"><span>' +
    stages[stage] +
    (decision?.model ? ' · ' + esc(decision.model) : '') +
    '</span><h2>' +
    esc(title) +
    '</h2><p>' +
    note +
    '</p></div>'
  )
}
function cell(stage, topic, decision) {
  const item = decision?.categories[topic]
  const level = item?.level || (item?.related ? 'RELATED' : null)
  return (
    '<button class="risk-cell ' +
    stage +
    '" data-topic="' +
    topic +
    '" data-stage="' +
    stage +
    '" aria-label="查看' +
    stages[stage] +
    topic +
    '分数明细" ' +
    (item ? '' : 'disabled') +
    '>' +
    '<span class="risk-score"><b>' +
    (item ? pct(item.risk_score) : '—') +
    '</b>' +
    (item ? tag(level) : '') +
    '</span>' +
    '<span class="track"><i style="--val:' +
    pct(item?.risk_score || 0) +
    ';--paint:' +
    (stage === 'before' ? '#94a5c6' : '#4057d9') +
    '"></i></span></button>'
  )
}
export function paint(data, waiting = false, cloud = null) {
  const keys = Object.keys(stages)
  el('verdict').innerHTML = keys.map((stage) => summary(stage, data?.[stage], waiting)).join('')
  el('analysis').innerHTML =
    '<div class="risk-grid risk-labels"><span>类别</span><span>训练前</span><span>训练后</span></div>' +
    cats
      .map(
        (c) =>
          '<div class="risk-grid risk-pair"><strong>' +
          icon(c, 16) +
          c +
          '</strong>' +
          keys.map((stage) => cell(stage, c, data?.[stage])).join('') +
          '</div>',
      )
      .join('') +
    '<div class="analysisFoot"><span>' +
    (data
      ? Number.isFinite(data.after_ms)
        ? '原始 ' + Math.round(data.before_ms) + ' ms · 训练后 ' + Math.round(data.after_ms) + ' ms'
        : '本机耗时 ' + Math.round(data.total_ms) + ' ms'
      : '同一段对话，分别计算四类风险分') +
    '</span>' +
    '<button id="json" ' +
    (data ? '' : 'disabled') +
    '>' +
    icon('json') +
    '查看 JSON</button></div>'
  el('json').onclick = () => jsonView(data, cloud)
  for (const btn of el('analysis').querySelectorAll('[data-topic]')) {
    const { topic, stage } = btn.dataset
    btn.onclick = () => explainTopic(topic, data[stage], stages[stage])
  }
}
