import { el, esc } from './ui.js'

const suggestions = { Pass: '通过', Review: '建议复核', Block: '建议拦截' }
const labels = { Normal: '正常', Porn: '色情', Abuse: '谩骂', Ad: '广告' }

export function cloudResult(data, message = '') {
  const panel = el('cloud-result')
  const title = '<strong>腾讯云 · 文本内容安全</strong>'
  if (!data) {
    panel.innerHTML = title + '<span class="small">' + esc(message || '尚未发送') + '</span>'
    return
  }
  const label = [labels[data.label], data.label, data.sub_label].filter(Boolean).join(' / ')
  const score = data.score == null ? '未返回' : data.score + ' / 100'
  const decision = suggestions[data.suggestion] || '请核对'
  const reasons = data.details
    .filter((d) => d.suggestion && d.suggestion !== 'Pass')
    .map((d) =>
      [d.label, d.sub_label, d.suggestion, d.score]
        .filter((v) => v != null && v !== '')
        .join(' · '),
    )
  panel.innerHTML =
    '<div class="cloud-top">' +
    title +
    '<span>' +
    esc(data.elapsed_ms) +
    ' ms</span></div>' +
    '<div class="cloud-values"><b data-suggestion="' +
    esc(data.suggestion) +
    '">' +
    esc(decision + ' · ' + data.suggestion) +
    '</b><span>' +
    esc(label || '未返回标签') +
    '</span><span>原始分 ' +
    esc(score) +
    '</span></div>' +
    '<details><summary>查看云端口径与请求编号</summary>' +
    '<p>腾讯云判断整段文本。分数描述子标签置信度，与本机按发言者判断的风险分口径不同。</p>' +
    reasons.map((line) => '<p>' + esc(line) + '</p>').join('') +
    '<p>' +
    esc(data.region) +
    ' · 策略 ' +
    esc(data.biz_type || '默认') +
    '</p>' +
    '<p>请求 ID　' +
    esc(data.request_id) +
    '</p></details>'
}
