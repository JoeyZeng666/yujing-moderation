import { el, esc, offline, pct, pp, icon, grades } from './ui.js'
import { get } from './client.js'
import { openFilteredCatalog } from './catalog.js'

const domains = {
  primary: ['主测试', 'holdout', '微博欺凌、针对个人的攻击和网页招揽。按原始样本数计算。'],
  social: ['仅微博', 'holdout', '只保留评论和互动，排除网页脱敏方式的影响。'],
  uniform: ['统一脱敏', 'holdout', '同一批网页重新脱敏后替换原来的 500 条，微博部分不变。'],
  bully: ['欺凌评论', 'holdout', '三位标注者意见一致的样本，未计入分歧较大的案例。'],
  reply: ['原帖与回复', 'holdout', '按原帖分组，标注只针对攻击他人的行为。'],
  web: ['网页招揽', 'holdout', '旧处理在 235 条广告里留下了特殊标记，可能高估区分能力。'],
  uniform_web: ['网页统一脱敏', 'holdout', '同一批网页用相同规则处理两类内容，不使用标签。'],
  ranked_sources: ['验证 · 评论与互动', 'nextdev', '本轮选择阈值和模型时用过这些记录。'],
  validation: ['验证 · 全部公开来源', 'nextdev', '包含 280 段只看格式也容易答对的混合通话。'],
  cold_dev: ['验证 · 冒犯评论', 'nextdev', 'COLD 冒犯标注。', { part: 'cold_dev' }],
  swsr: ['验证 · 性别歧视', 'nextdev', 'SWSR 性别歧视标注。', { part: 'swsr' }],
  tele: [
    '验证 · 混合通话',
    'nextdev',
    '整段通话的标签，数据来源存在明显格式差异，仅作诊断。',
    { part: 'tele' },
  ],
  v1real: ['补充 · 历史微博', 'real', '曾用于旧版评估，保留为历史对照。'],
  synthetic: ['补充 · 合成对话', 'test', '人工构造的互动，排除缺少必要信息的记录。'],
  legacy_dev: ['验证 · 合成对话', 'dev', '用于选模的历史对话，排除缺少必要信息的记录。'],
}
const systems = { before: '原始 Kev', tencent: '腾讯云', after: '训练后' }
const order = Object.keys(systems)
const heading = {
  accuracy: '准确率',
  precision: '精确率',
  recall: '召回率',
  f1: 'F1',
  fpr: '误报率',
}
const shortcuts = ['primary', 'social', 'uniform']
const num = (n) => n.toLocaleString('zh-CN')
const cells = (values, kind = 'td') => values.map((v) => `<${kind}>${v}</${kind}>`).join('')
const table = (
  headers,
  rows,
) => `<div class="table"><table><thead><tr>${cells(headers, 'th')}</tr></thead>
<tbody>${rows.map((r) => `<tr>${cells(r)}</tr>`).join('')}</tbody></table></div>`
const note = (s) => `<p class="small bench-note">${s}</p>`
const openSection = (name, body) =>
  `<details class="card bench-panel"><summary>${name}</summary>${body}</details>`
const button = (text, filter = '') =>
  offline
    ? text
    : `<button type="button" class="link" data-error="${filter}">${text} ${icon('arrow', 14)}</button>`
let current = 'primary',
  metric = 'accuracy',
  snapshot

function selector(m) {
  const label = (k) => esc(domains[k][0]) + ' · ' + num(m[k].n)
  return `<div class="bench-selector">
      <div class="bench-choices" aria-label="测试范围">${shortcuts.map((k) => `<button type="button" data-scope="${k}" aria-pressed="${current === k}">${label(k)}</button>`).join('')}</div>
      <select aria-label="选择评测分组" id="bench-scope">${Object.keys(domains)
        .map((k) => `<option value="${k}" ${current === k ? 'selected' : ''}>${label(k)}</option>`)
        .join('')}</select>
  </div>`
}

function chart(d) {
  const bars = order
    .map((key) => {
      const value = d[key][metric]
      return `<div class="bench-bar ${key}"><span>${systems[key]}</span><div class="bench-track"><i style="width:${pct(value)}"></i></div><strong>${pct(value)}</strong></div>`
    })
    .join('')
  const diff = pp(d.tencent[metric], d.after[metric])
  const favorable = (d.after[metric] - d.tencent[metric]) * (metric === 'fpr' ? -1 : 1) > 0
  const counts = d.paired
  const context = counts
    ? `<p>准确率差的 95% 区间为 <strong>${pp(0, counts.ci95[0])} 至 ${pp(0, counts.ci95[1])}</strong> 个百分点。按来源、对话组进行 ${num(counts.reps)} 次配对抽样。${counts.ci95[0] <= 0 && counts.ci95[1] >= 0 ? '区间包含 0，无法确定哪一方更准。' : ''}</p>`
    : `<p>本组用作验证或补充测试，单独展示，不进入主测试总分。</p>`
  return `<div class="bench-top">
  <section class="card bench-panel bench-plot">
    <div class="row"><h2>${domains[current][0]} <small>${num(d.n)} 条</small></h2>
      <select id="bench-metric" aria-label="选择对比指标">${Object.entries(heading)
        .map(([k, v]) => `<option value="${k}" ${metric === k ? 'selected' : ''}>${v}</option>`)
        .join('')}</select></div>
    <div class="bench-bars">${bars}</div>
    <div class="bench-axis"><span>0%</span><span>50%</span><span>100%</span></div>
    <div class="bench-delta">训练后相较腾讯云，${heading[metric]} <b class="${favorable ? 'pos' : 'neg'}">${diff}</b> 个百分点${metric === 'fpr' ? '，越低越好' : ''}</div>
  </section>
  <section class="card bench-panel bench-errors">
    <h2>哪些消息判错了</h2>
    <div class="bench-decisions"><span>标注情况</span><span>腾讯云</span><span>训练后</span></div>
    ${['fp', 'fn']
      .map(
        (
          k,
          i,
        ) => `<div class="bench-decisions"><span>${i ? '漏报' : '误报'} <small> / ${num(i ? d.after.tp + d.after.fn : d.after.fp + d.after.tn)}</small></span>
      ${['tencent', 'after'].map((s) => `<strong>${button(num(d[s][k]), (s === 'after' ? 'local_' : 'cloud_') + k)}</strong>`).join('')}</div>`,
      )
      .join('')}
    ${counts ? `<div class="bench-wins">${button('仅本机判对 ' + counts.local_only, 'local_win')}${button('仅云端判对 ' + counts.cloud_only, 'cloud_win')}</div>` : ''}
    ${context}
  </section></div>`
}

function rowMetrics(k, v) {
  return [
    k,
    num(v.tn + v.tp),
    ...[v.accuracy, v.precision, v.recall, v.f1, v.fpr].map(pct),
    v.fp,
    v.fn,
  ]
}
function details(d, s) {
  const cols = ['系统', '判对', '准确率', '精确率', '召回率', 'F1', '误报率', '误报', '漏报']
  const names = {
    before: '原始 Kev · 0.8B',
    tencent: '腾讯云 · 默认策略',
    after: '<b>' + esc(s.model) + ' · 训练后</b>',
  }
  return `<section class="card bench-panel">
    <div class="row"><h2>同一批文本上的表现</h2>${offline ? '' : button('查看样本')}</div>
    ${table(
      cols,
      order.map((k) => rowMetrics(names[k], d[k])),
    )}
    ${note(esc(domains[current][2]) + ' 腾讯云将 ' + d.reviews + ' 条建议复核计为提示风险。本机有 ' + d.unknown + ' 条仅报信息不足，计为未提示。' + (d.excluded ? d.excluded + ' 条缺少风险标注，不计入准确率。' : ''))}
    <details class="bench-extra"><summary>调整审核标准后会怎样</summary>
      ${table(cols, [rowMetrics('腾讯云 · 仅 Block', d.block), rowMetrics('本机 · 较高阈值', d.low_fp)])}
      ${note('本机较高阈值为 ' + (100 * s.winner.strict).toFixed(2) + '%，取自验证集负例风险分的第 95 百分位。实际误报率会随来源变化。两项均为补充计算，不改变主结果。')}
      ${d.target ? note('如果只算来源标注的对应类别，本机训练前准确率为 ' + pct(d.target.before.accuracy) + '，训练后为 ' + pct(d.target.after.accuracy) + '。云端类目定义不同，主表按任意风险提示计。') : ''}
    </details>
  </section>`
}

function bySource(m) {
  const rows = ['bully', 'reply', 'web', 'uniform_web'].map((k) => {
    const d = m[k]
    const label = `<button class="link" data-scope="${k}">${domains[k][0]}</button>`
    return [
      label,
      num(d.n),
      ...order.map((s) => pct(d[s].accuracy)),
      pp(d.tencent.accuracy, d.after.accuracy),
    ]
  })
  return `<section class="card bench-panel"><h2>分开看三类任务</h2>
      ${table(['来源', '数量', '原始 Kev', '腾讯云', '训练后', '相差百分点'], rows)}
      ${note('三项原始任务等权时，本机准确率 ' + pct(m.macro.after) + '，腾讯云 ' + pct(m.macro.tencent) + '。原始网页的遮盖标记会暴露类别，最后一行复用同一批编号，统一处理两类文本。')}
    </section>`
}

function probes(m) {
  const format = (d, s) => `${num(d[s])} / ${num(d.n)} · ${pct(d[s] / d.n)}`
  const labels = [
    ['诈骗短信', m.fraud],
    ['公共议题', m.politics],
    ...Object.entries(m.special).map(([k, r]) => ['专项 · ' + esc(k), r]),
  ]
  return `<section class="card bench-panel"><h2>哪些样本只能看提示率</h2>
    ${table(
      ['来源', '原始 Kev', '腾讯云', '训练后'],
      labels.map(([label, d]) => [label, ...order.map((s) => format(d, s))]),
    )}
    ${note('诈骗短信只有正例。训练后有 ' + m.fraud.after_specific + ' 条明确判为诈骗，其他提示可能来自别的风险类别。公共议题只有话题标注，本机识别到 ' + m.politics.after_specific + ' 条涉政话题。普通讨论不能算作违规。ChineseSafe 保留原始标签，变体词也可能出现在正常文本里。')}
  </section>`
}

function supplement(m) {
  const v = m.variants
  const a = m.spelling_pairs
  const groups = Object.keys(v).map((k) => [
    esc(k),
    v[k].clean.n,
    ...order.map((s) => pct(v[k].clean[s].accuracy) + ' → ' + pct(v[k].changed[s].accuracy)),
  ])
  const levels = m.levels
  const gradeRows = ['P0', 'P1', 'P2', 'NONE', 'UNKNOWN'].map((k) => [
    k + ' · ' + grades[k],
    levels.after[k].n,
    levels.before[k].exact,
    levels.after[k].exact,
    levels.after[k].flagged,
  ])
  return (
    openSection(
      '改写测试 · ' + a.n + ' 组原句与变体',
      table(['写法', '组数', '原始 Kev', '腾讯云', '训练后'], groups) +
        note(
          '箭头表示同一语义改写前后的准确率。本机有 ' +
            a.after.lost +
            ' 组从对变错，' +
            a.after.gained +
            ' 组从错变对。腾讯云分别为 ' +
            a.tencent.lost +
            ' 组和 ' +
            a.tencent.gained +
            ' 组。全部为合成题。',
        ),
    ) +
    openSection(
      '上下文与风险等级 · ' + levels.after.n + ' 条合成对话',
      table(['预期等级', '数量', '原始判对', '训练后判对', '训练后提示风险'], gradeRows) +
        note(
          '完整等级准确率从 ' +
            pct(levels.before.correct / levels.before.n) +
            ' 变为 ' +
            pct(levels.after.correct / levels.after.n) +
            '。云端不提供本项目的分级。',
        ) +
        note(
          '对话里同一句话换了上文，风险随之改变。' +
            m.pairs.n +
            ' 组中，两边情境都答对的组数为原始 Kev ' +
            m.pairs.before +
            '，腾讯云 ' +
            m.pairs.tencent +
            '，训练后 ' +
            m.pairs.after +
            '。',
        ) +
        table(
          ['风险类别', '原始 F1', '训练后 F1', '本机误报', '本机漏报'],
          Object.entries(m.categories).map(([c, d]) => [
            esc(c),
            pct(d.before.f1),
            pct(d.after.f1),
            d.after.fp,
            d.after.fn,
          ]),
        ),
    )
  )
}
function method(s) {
  const q = s.quality
  const c = s.coverage
  const p = s.prompts
  const prompt = [
    ['短问题', 'before-short'],
    ['中文说明', 'before-zh'],
    ['社交场景说明', 'before-social'],
  ].map(([label, k]) => [label, pct(p[k].public.accuracy), pct(p[k].social.grade_acc)])
  return openSection(
    '提示词、训练数据与云端用量',
    '<h3>仅替换原始 Kev 的提问方式</h3>' +
      table(['输入方式', '公开验证准确率', '合成验证等级准确率'], prompt) +
      note('同一权重，阈值固定为 50%。公开验证集 1,239 条含混合通话，合成验证集 514 条。') +
      '<h3>模型怎样选出来</h3>' +
      note(
        `本轮训练 ${num(s.winner.n_train)} 条，其中 ${num(q.accepted.cold_train + q.accepted.cold + q.accepted.swsr)} 条为公开冒犯或歧视标注，${num(q.accepted.train + q.accepted.train2 + q.accepted.train3)} 条为四类合成对话。公开标注只训练对应风险项。${num(q.purposes.excluded)} 条候选未进入正式训练。`,
      ) +
      note(
        `混合通话只看外形特征就能判对 ${pct(q.shortcuts.tele.shape.accuracy)}，本轮不靠这部分选择模型。其余验证样本按组分开，${num(q.purposes.threshold)} 条定阈值，${num(q.purposes.rank)} 条排出模型次序。最终使用第 ${s.release.epoch} 轮，原始阈值为 ${pct(s.release.threshold)}。`,
      ) +
      note(`选择结果指纹　<code>${esc(s.release.lock)}</code>`) +
      '<h3>云端回执</h3>' +
      note(
        `本轮共 ${num(c.successful)} 次成功评测。统一脱敏时复用 ${c.reused} 条输入相同的回执。云端返回耗时中位数为 ${c.p50_ms} ms，95% 在 ${c.p95_ms} ms 以内。`,
      ),
  )
}

function trafficRows(d, rate) {
  const titles = { tencent: '腾讯云', after: '训练后', low_fp: '本机较高阈值' }
  const estimates = ['tencent', 'after', 'low_fp'].map((k) => {
    const tp = rate * d[k].recall
    const fp = (1 - rate) * d[k].fpr
    return [
      titles[k],
      num(Math.round(10000 * tp)),
      num(Math.round(10000 * fp)),
      num(Math.round(10000 * (rate - tp))),
      tp + fp ? pct(tp / (tp + fp)) : '—',
    ]
  })
  return table(['每万条', '检出', '误报', '漏报', '预计精确率'], estimates)
}
function traffic(d) {
  return openSection(
    '风险消息很少时，每万条会有多少误报',
    `<div class="row bench-prevalence"><label for="bench-rate">假设有风险的消息占比</label>
    <select id="bench-rate"><option value="0.001">0.1%</option><option value="0.01" selected>1%</option><option value="0.05">5%</option><option value="0.1">10%</option><option value="0.5">50%</option></select></div>
    <div id="traffic-results" aria-live="polite">${trafficRows(d, 0.01)}</div>` +
      note(
        '仅作假设推算，沿用所选分组的误报率和召回率。1% 是演示输入。未获得产品实际风险占比或真实私聊样本，不能作为线上效果承诺。',
      ),
  )
}

function render() {
  const m = snapshot.metrics
  const d = m[current]
  const box = el('benchmark')
  box.innerHTML =
    selector(m) +
    chart(d) +
    details(d, snapshot) +
    '<div class="bench-guard">独立测试以原始风险标注为准。腾讯云计入 Review 和 Block，本机计入任一 P 级。样本接近正负各半，真实私聊的风险占比可能低得多。</div>' +
    traffic(d) +
    bySource(m) +
    probes(m) +
    supplement(m) +
    method(snapshot)
  el('bench-rate').onchange = (e) => {
    el('traffic-results').innerHTML = trafficRows(d, Number(e.target.value))
  }
  el('bench-scope').onchange = (e) => select(e.target.value)
  el('bench-metric').onchange = (e) => {
    metric = e.target.value
    render()
    el('bench-metric').focus({ preventScroll: true })
  }
  box.onclick = (e) => {
    const btn = e.target.closest('button')
    if (!btn) return
    if (btn.dataset.scope) return select(btn.dataset.scope)
    if (!Object.hasOwn(btn.dataset, 'error')) return
    const [, split, , params] = domains[current]
    const query = params
      ? { ...params }
      : ['synthetic', 'validation', 'legacy_dev'].includes(current)
        ? {}
        : { scope: current }
    if (btn.dataset.error) query.compare = btn.dataset.error
    openFilteredCatalog(split, query)
  }
}
function select(key) {
  if (!Object.hasOwn(domains, key)) return
  current = key
  render()
  if (el('benchmark').getBoundingClientRect().top < 0) window.scrollTo(0, 0)
}

export async function openCompetition() {
  if (!snapshot) snapshot = offline ? window.SNAPSHOT.competition : await get('/api/competition')
  el('bench-csv').hidden = offline
  el('bench-sub').textContent =
    '训练后使用 ' +
    snapshot.model +
    '。' +
    (snapshot.release.family === 'macbert'
      ? '与原始 Kev 的差异同时包含换模型和训练的影响。'
      : '原始与微调模型共用 Kev 底座。') +
    '浏览不消耗云端额度。'
  render()
}
