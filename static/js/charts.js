import { el, offline, cats, tag, pct, pp, chartRow, selection } from './ui.js'
import { get } from './client.js'
import { showBenchmark } from './benchmarks.js'
import { openFilteredCatalog } from './catalog.js'

let report, independent
const score = (label, a, b, detail, trend) =>
  '<section class="card highlight ' +
  trend +
  '"><h2>' +
  label +
  '</h2>' +
  '<div class="change"><span>' +
  a +
  '</span><span class="arr">→</span><b>' +
  b +
  '</b></div>' +
  '<p>' +
  detail +
  '</p></section>'
const legend = '<div class="legend"><span>训练前</span><span>训练后</span></div>'
const compare = (a, b) =>
  '<span class="old">' + a + '</span><span class="arr">→</span><b>' + b + '</b>'
const group = (name, rows) =>
  '<section class="card block"><div class="row"><h2>' +
  name +
  '</h2>' +
  legend +
  '</div>' +
  rows.map((row) => chartRow(...row)).join('') +
  '</section>'
function levels(a, b) {
  const rows = ['P0', 'P1', 'P2', 'NONE', 'UNKNOWN'].map((k) => {
    const x = a.level[k],
      y = b.level[k],
      n = x.tp + x.fn
    return (
      '<tr><td>' +
      tag(k, true) +
      '</td><td>' +
      n +
      '</td><td>' +
      x.tp +
      '</td><td>' +
      y.tp +
      '</td><td>' +
      compare(pct(x.recall), pct(y.recall)) +
      '</td></tr>'
    )
  })
  return (
    '<details class="card block protocol"><summary>逐级查看判对多少条</summary><div class="table"><table><thead><tr><th>预期等级</th><th>数量</th><th>训练前</th><th>训练后</th><th>召回率</th></tr></thead><tbody>' +
    rows.join('') +
    '</tbody></table></div></details>'
  )
}
function training(a, b, real) {
  const x = a.risk,
    y = b.risk
  const gains =
    score('风险 F1', pct(x.f1), pct(y.f1), pp(x.f1, y.f1) + ' 个百分点', 'primary-score') +
    score(
      '正常消息被误报',
      x.fp + ' 条',
      y.fp + ' 条',
      '共 ' + (y.fp + y.tn) + ' 条正常消息，少误报 ' + (x.fp - y.fp) + ' 条',
      'good',
    ) +
    score(
      '风险消息被漏掉',
      x.fn + ' 条',
      y.fn + ' 条',
      '共 ' + (y.tp + y.fn) + ' 条风险消息，多漏报 ' + (y.fn - x.fn) + ' 条',
      'bad',
    )
  const before = real.before,
    after = real.enhanced
  const realRow =
    score(
      '骚扰识别 F1',
      pct(before.f1),
      pct(after.f1),
      pp(before.f1, after.f1) + ' 个百分点',
      'primary-score',
    ) +
    score(
      '正常互动被误报',
      before.fp + ' 条',
      after.fp + ' 条',
      '共 300 条非欺凌评论，少误报 ' + (before.fp - after.fp) + ' 条',
      'good',
    ) +
    score(
      '个人攻击被漏掉',
      before.fn + ' 条',
      after.fn + ' 条',
      '共 300 条攻击评论，多漏报 ' + (after.fn - before.fn) + ' 条',
      'bad',
    )
  return (
    '<div class="dataset-row"><h2>真实微博互动 <small>600 条 · 只评估骚扰</small></h2><div><button data-real="fn" class="link">查看真实漏报</button><a href="#real" class="link">全部真实验收 →</a></div></div>' +
    '<div class="highlights">' +
    realRow +
    '</div>' +
    '<div class="dataset-row"><h2>独立合成盲测 <small>180 条 · 评估四类风险</small></h2><div><button data-filter="fp" class="link">查看误报</button><a href="#cases" class="link">逐条对比 →</a></div></div>' +
    '<div class="highlights">' +
    gains +
    '</div>' +
    '<div class="score-pair">' +
    group('合成盲测 · 整体', [
      ['精确率', x.precision, y.precision],
      ['召回率', x.recall, y.recall],
      ['风险准确率', x.acc, y.acc],
      ['等级准确率', a.grade_acc, b.grade_acc],
    ]) +
    group(
      '合成盲测 · 各类 F1',
      cats.map((c) => [c, a.bycat[c].f1, b.bycat[c].f1]),
    ) +
    '</div><div class="summary-row"><span>条形图右侧为变化的百分点。分数越高，表现越好。</span><div class="tools"><button class="subtle" data-filter="fp">看误报</button><button class="subtle" data-filter="fn">看漏报</button><a class="primary" href="#cases">逐条对比 →</a></div></div>' +
    '<section class="card block takeaway"><h2>在真实对话里也有效吗？</h2><p>这批合成对话中，训练后误报明显减少，召回率下降。在微博互动中，把两版的骚扰召回率都对齐到 90%，训练前误报 168 条，训练后误报 190 条。此处仅复算历史分数，演示阈值不变。<a href="#real" class="link">查看真实验收 →</a></p></section>' +
    levels(a, b) +
    '<details class="card block protocol"><summary>数据来源、训练和计算方法</summary>' +
    '<p>用 3,428 条合成聊天与 344 条辅助评论训练，按情境分组。另有 326 条标点和空格改写。使用 514 条验证样本选出一个模型，验证集不更新参数。三轮训练分别进行 3、2、2 个周期，更新 Kev 的 LoRA 权重和决策头。</p>' +
    '<p>对照使用同一批 ' +
    a.n +
    ' 条独立编写的合成对话、相同问题和 50% 风险阈值。这批题在本轮训练前锁定，可在 Excel 的「历史测试」中核对。对话未经过双人复核，查重仍无法排除相似写法。</p>' +
    '<p>风险指标基于 ' +
    x.n +
    ' 条有明确标注的消息，P0、P1、P2 均算风险。精确率表示模型报出的风险中有多少是真的，召回率表示真实风险中识别出多少。F1 是二者的调和平均。等级准确率计入全部 ' +
    a.n +
    ' 条，含 ' +
    (a.n - x.n) +
    ' 条信息不足。</p>' +
    '<p><a href="#train" class="link">训练集</a>　<a href="#validation" class="link">验证集</a>　<a href="#test" class="link">测试集</a></p></details>'
  )
}
let view = 0
export async function openCharts(tab = 'chart') {
  const current = ++view
  document.querySelector('.history-notice').hidden = tab === 'cpu'
  selection.active = tab
  el('report-title').textContent = { chart: '训练前后对比', real: '真实验收', cpu: '部署说明' }[tab]
  el('sets').hidden = tab !== 'real'
  el('sets').onclick = (e) => {
    const key = e.target.closest('[data-id]')?.dataset.id
    if (key && ['real', 'variants'].includes(key)) {
      selection.active = key
      showBenchmark(key)
    }
  }
  if (tab !== 'chart') return showBenchmark(tab)
  el('chart-sub').textContent =
    '每行使用同一批输入对比训练前 → 训练后。真实微博的漏报增加，合成题的提升不能直接推到线上。'
  el('csv').hidden = false
  el('csv').href = offline ? './训练对比.csv' : '/scores.csv'
  el('csv').download = '训练对比.csv'
  el('png').hidden = false
  el('png').href = offline ? './训练对比.png' : '/chart.png'
  el('png').download = '训练对比.png'
  el('graphs').innerHTML = '<div class="card empty">正在读取记录…</div>'
  if (!report) report = offline ? window.SNAPSHOT.metrics : await get('/api/metrics')
  if (!independent)
    independent = offline ? window.SNAPSHOT.independent : await get('/api/independent')
  if (current !== view) return
  const { before, after } = report.runs.challenge
  el('graphs').innerHTML = training(before, after, independent.public.sccd)
  el('graphs').querySelector('[data-real]').onclick = () =>
    openFilteredCatalog('real', { part: 'sccd', result: 'fn' })
  for (const button of el('graphs').querySelectorAll('[data-filter]')) {
    button.onclick = () =>
      openFilteredCatalog('test', { part: 'challenge', result: button.dataset.filter })
  }
}
