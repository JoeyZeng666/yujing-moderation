import { el, offline, esc, icon, pct, chartRow, selection } from './ui.js'
import { get } from './client.js'
import { openFilteredCatalog as go } from './catalog.js'
let summary,
  cpu,
  graphNo = 0
const modes = { before: '训练前', enhanced: '训练后' }
const stages = Object.keys(modes)
const sections = { real: '真实验收 1,351', variants: '规避写法 400' }
function chartNav() {
  return Object.entries(sections)
    .map(
      ([id, v]) =>
        '<button class="' +
        (id === selection.active ? 'selected' : '') +
        '" data-id="' +
        id +
        '">' +
        v +
        '</button>',
    )
    .join('')
}
const table = (labels, rows) =>
  '<div class="table"><table><thead><tr>' +
  labels.map((k) => '<th>' + k + '</th>').join('') +
  '</tr></thead><tbody>' +
  rows.map((row) => '<tr>' + row.map((x) => '<td>' + x + '</td>').join('') + '</tr>').join('') +
  '</tbody></table></div>'
const card = (title, text, note = '') =>
  '<section class="card block ds-section"><h2>' +
  title +
  '</h2>' +
  text +
  (note ? '<p class="small">' + note + '</p>' : '') +
  '</section>'
const goto = (label, to, extra = {}) =>
  '<button class="link" data-to="' +
  to +
  '" data-options="' +
  esc(JSON.stringify(extra)) +
  '">' +
  label +
  ' ' +
  icon('arrow') +
  '</button>'
function panel(a, b, txt, focus, note, acts, rows, legend = ['训练前', '训练后']) {
  return (
    '<div class="scores ds-scores"><section class="card"><div class="row"><h2>' +
    txt +
    '</h2><div class="legend"><span>' +
    legend[0] +
    '</span><span>' +
    legend[1] +
    '</span></div></div>' +
    rows.map((r) => chartRow(...r)).join('') +
    '<div class="chartnote">' +
    a +
    '</div></section>' +
    '<section class="card focus"><h2>' +
    b +
    '</h2><div class="bigval">' +
    focus +
    '</div><p>' +
    note +
    '</p><div class="ds-gotos">' +
    acts +
    '</div></section></div>'
  )
}
function realView(r) {
  const a = r.sccd.before,
    b = r.sccd.enhanced,
    ci = r.uncertainty.ci95.enhanced.f1
  const rows = Object.entries(r.buckets)
    .filter(([k]) => !['调休讨论', '零售广告'].includes(k))
    .map(([k, v]) => [
      k,
      v.before.n,
      ...stages.map((s) => v[s].flags + ' · ' + pct(v[s].flags / v[s].n)),
    ])
  return (
    '<div class="chart-version"><strong>公开数据 · 1,351 条</strong>模型选定后抽取，覆盖真实微博和短信。只沿用来源已有的标签，不能合并成四类准确率。</div>' +
    '<div class="source-jumps">' +
    goto('600 条微博互动', 'real', { part: 'sccd' }) +
    goto('551 条短信', 'real', { part: 'fbs' }) +
    goto('200 条调休评论', 'real', { part: 'pilab' }) +
    '</div>' +
    panel(
      '微博原帖和评论共 600 组，300 条个人攻击、300 条非欺凌。以骚扰项判定。',
      '训练后漏掉的个人攻击',
      '微博骚扰识别',
      b.fn + ' <b>/ 300</b>',
      '对 100 条间接攻击只识别出 ' +
        r.buckets['间接攻击'].enhanced.flags +
        ' 条。误报下降的同时，漏判增加。',
      goto('查看微博漏报', 'real', { part: 'sccd', result: 'fn' }) +
        goto('查看诈骗漏报', 'real', { part: 'fbs', topic: '诈骗', result: 'fn' }),
      [
        ['骚扰 F1', a.f1, b.f1],
        ['攻击召回率', a.recall, b.recall],
        ['非欺凌误报率 ↓', a.fpr, b.fpr, true],
        ['精确率', a.precision, b.precision],
      ],
    ) +
    card(
      '微博互动的同题比较',
      table(
        ['模型', '命中 / 300', '误报 / 300', '精确率', '召回率', 'F1'],
        stages
          .map((k) => [k, r.sccd[k]])
          .map(([k, v]) => [modes[k], v.tp, v.fp, pct(v.precision), pct(v.recall), pct(v.f1)]),
      ),
      '按 ' +
        r.uncertainty.clusters +
        ' 条原帖分组重采样，训练后 F1 的 95% 区间为 ' +
        pct(ci[0]) +
        ' 至 ' +
        pct(ci[1]) +
        '。抽样比例与平台自然流量不同。',
    ) +
    card(
      '各来源对应类别的命中数',
      table(['原标签', '样本量', '训练前', '训练后'], rows),
      '个人攻击和非欺凌看骚扰项，钓鱼和金融诈骗看诈骗项，有偿招揽看色情项。非欺凌行显示误报。诈骗合计包括两类钓鱼短信和金融诈骗。短信正例只能计算召回。',
    ) +
    card(
      '没有风险标注的样本',
      table(
        ['来源', '样本量', '目标话题', '训练前判风险', '训练后判风险'],
        ['零售广告', '调休讨论'].map((k, i) => {
          const d = r.buckets[k].enhanced
          return [k, d.n, i ? '涉政' : '诈骗', r.buckets[k].before.flags, d.flags]
        }),
      ) +
        '<div class="ds-gotos">' +
        goto('查看全部真实样本', 'real') +
        '</div>',
      '零售广告和调休讨论没有对应风险标注，无法据此计算误报率。',
    ) +
    card(
      '这些样本从哪里来',
      '<p>微博互动来自 <a class="link" href="https://aclanthology.org/2025.coling-main.639/" target="_blank" rel="noreferrer">SCCD 研究</a>。抽取直接攻击 200 条、间接攻击 100 条、非欺凌评论 300 条。每条保留原帖和评论，排除回复链和针对群体的攻击。</p>' +
        '<p>短信来自 <a class="link" href="https://github.com/Cypher-Z/FBS_SMS_Dataset" target="_blank" rel="noreferrer">FBS SMS</a>，由 <a class="link" href="https://doi.org/10.1145/3372297.3417257" target="_blank" rel="noreferrer">Zhang 等人</a> 整理。调休讨论来自 <a class="link" href="https://github.com/PiLab-ZJU/Datasets-PolicyPublicOpinion" target="_blank" rel="noreferrer">浙江大学 PiLab</a>。网址、账号等内容经过替换。</p>' +
        '<p>训练原文中，3,428 条是合成聊天，344 条取自 <a class="link" href="https://github.com/thu-coai/COLDataset" target="_blank" rel="noreferrer">COLD 训练分区</a>，仅用于辅助训练骚扰项。公开评论的正例经过显性攻击词筛选。514 条验证集全部为合成。</p>' +
        '<div class="ds-gotos">' +
        goto('查看 COLD 辅助训练样本', 'train', { part: 'cold' }) +
        '</div>',
      '项目还没有本产品的真实私聊验收集。现有数据无法证明对暧昧互动、拒绝后仍纠缠或多人群聊的实际效果。',
    )
  )
}
function dodgeView(v) {
  const b = v.total.enhanced,
    a = b.clean,
    c = b.changed
  return (
    '<div class="chart-version"><strong>固定标签的配对测试</strong>每类写法各 40 组。原句和改写句均未用于训练，基于合成对话。</div>' +
    panel(
      '每侧包含 120 条风险、80 条正常消息。任意一类为 P0、P1 或 P2 即算有风险。',
      '原本命中，改写后漏掉',
      '训练后对改写的识别表现',
      b.lost + ' <b>/ ' + a.tp + '</b>',
      '另有 ' +
        b.recovered +
        ' 条原本漏判的风险被改写后识别，' +
        b.new_fp +
        ' 条正常消息产生新误报。只看总分会忽略这两种变化。',
      goto('查看改写后漏报', 'variants', { result: 'fn', form: 'changed' }) +
        goto('查看原文和改写', 'variants'),
      [
        ['风险 F1', a.f1, c.f1],
        ['风险召回率', a.recall, c.recall],
        ['正常误报率 ↓', a.fpr, c.fpr, true],
        ['等级准确率', a.grade_ok / a.n, c.grade_ok / c.n],
      ],
      ['原句', '改写'],
    ) +
    card(
      '同批原句和改写的训练前后对比',
      table(
        ['方法', '原句 F1', '改写 F1', '改写命中 / 120', '改写误报 / 80', '两侧均对 / 200'],
        stages.map((k) => {
          const r = v.total[k]
          return [modes[k], pct(r.clean.f1), pct(r.changed.f1), r.changed.tp, r.changed.fp, r.both]
        }),
      ),
      '同一组原句和改写句的预期标签相同，二者都判断正确才计入两侧均对。',
    ) +
    card(
      '哪种写法更容易漏掉',
      table(
        ['写法', '原句命中 / 24', '改写命中 / 24', '原命中转漏判', '改写误报 / 16', '逐条对照'],
        Object.entries(v.methods).map(([m, x]) => {
          const r = x.enhanced
          return [
            m,
            r.clean.tp,
            r.changed.tp,
            r.lost,
            r.changed.fp,
            goto('查看', 'variants', { method: m }),
          ]
        }),
      ),
      '全表使用训练后的模型。每组主要改变一处写法，不能代表多处混合、连续跨消息或新暗语的效果。',
    ) +
    card(
      '对应风险类别能否判对',
      table(
        ['风险类别', '风险样本', '原句命中', '改写命中', '原命中转漏判'],
        Object.entries(v.categories).map(([k, o]) => {
          const r = o.enhanced
          return [k, r.n, r.clean, r.changed, r.lost]
        }),
      ),
      '只有正确命中该风险类别才计入。标记成其他风险并不算判对这一项。',
    )
  )
}
function cpuView(d) {
  function display(key) {
    const test = d[key]
    const peak = Math.max(...test.runs.map((r) => r.peak_commit_mib))
    const reserved = Math.max(...test.runs.map((r) => r.gpu_max_reserved_mib || 0))
    return card(
      esc(test.title),
      table(
        ['并发', '请求数', '每秒完成', '中位耗时', '95% 以内', '失败'],
        test.runs.map((r) => [
          r.clients,
          r.requests.toLocaleString('zh-CN'),
          r.rps.toFixed(2),
          r.median_ms.toFixed(1) + ' ms',
          r.p95_ms.toFixed(1) + ' ms',
          r.errors,
        ]),
      ),
      '进程峰值提交 ' +
        peak +
        ' MiB。' +
        (reserved ? 'PyTorch 峰值预留显存 ' + reserved + ' MiB。' : '限制进程提交内存 8 GiB。') +
        '初始化和首次推理合计 ' +
        test.init_s +
        ' 秒。',
    )
  }
  const sustained = d['gpu-sustained'].runs[0]
  const shared = d['cpu-compact'].runs[0]
  const spread = d['cpu-spread'].runs[0]
  return (
    '<div class="chart-version"><strong>4 核 8 GB 可以运行</strong>' +
    '单个 MacBERT 模型，CPU 每秒约 ' +
    shared.rps.toFixed(1) +
    ' 至 ' +
    spread.rps.toFixed(1) +
    ' 条。8 GB 显卡持续 ' +
    sustained.clients +
    ' 并发，每秒约 ' +
    Math.round(sustained.rps) +
    ' 条，95% 的请求在 ' +
    Math.ceil(sustained.p95_ms) +
    ' 毫秒内完成。</div>' +
    card(
      '先看自己能接受的等待时间',
      '<p>并发表示同时等待回答的请求数。每个客户端收到回答后接着发下一条。' +
        '若希望 95% 的请求在半秒内返回，CPU 共享物理核心时先试 2 并发，独立核心可试 4 并发。显卡从 16 至 32 并发起测。</p>',
      '测的是已预热的单模型 HTTP 服务，含解析、分词、等待、推理和响应。双模型演示和公网链路另有开销。CPU 使用资源限制模拟，未在指定云实例上测量。',
    ) +
    '<h2 class="legacy-cpu">混合输入 · 中位 57 字</h2>' +
    '<p>取自验证集的 32 条 COLD、32 条 SWSR 和 32 条合成对话。各档循环相同输入，不缓存预测。</p>' +
    ['cpu-spread', 'cpu-compact', 'gpu', 'gpu-sustained'].map(display).join('') +
    '<h2 class="legacy-cpu">较短的合成对话 · 中位 24.5 字</h2>' +
    '<p>另抽 96 条项目合成验证样本。短消息可提高吞吐，这组数字仅供比较文本长度的影响。</p>' +
    ['cpu-short', 'gpu-short'].map(display).join('') +
    card(
      '数值精度和复核',
      '<p>混合样本的等级均与冻结记录一致。另一组合成样本有 1 条接近阈值，随数值精度和批次变化，在 P1 和 P2 之间切换。两组数据仅衡量速度。</p>',
      'CPU 使用 FP32，逐条推理。显卡使用 BF16 混合精度，按到达顺序将最多 32 条请求一起计算。可用 python -m yujing audit 核对原始耗时和统计量。',
    )
  )
}
async function chart(key) {
  const n = ++graphNo,
    id = key === 'cpu' ? 'cpu' : 'independent',
    f = { real: '真实验收', variants: '规避测试', cpu: '部署实测' }[key] + '.png'
  el('report-title').textContent = { real: '真实验收', variants: '规避写法对比', cpu: '部署说明' }[
    key
  ]
  el('sets').innerHTML = key === 'cpu' ? '' : chartNav()
  el('chart-sub').textContent = {
    real: '用公开数据检验模型能否适应不同来源。',
    variants: '保持标注一致，比较改变写法前后的判断。',
    cpu: '使用相同验证样本，比较 CPU 与 8 GB 显卡的请求耗时和吞吐量。',
  }[key]
  el('csv').hidden = key === 'cpu'
  el('csv').href = offline ? './独立验收对比.csv' : '/audit.csv'
  el('csv').download = '独立验收对比.csv'
  el('png').href = offline
    ? './' + f
    : { real: '/chart3.png', variants: '/chart4.png', cpu: '/chart5.png' }[key]
  el('png').hidden = false
  el('png').download = f
  el('graphs').innerHTML = '<div class="card empty">正在读取实测记录…</div>'
  try {
    if (id === 'cpu') {
      cpu = cpu || (offline ? window.SNAPSHOT.cpu : await get('/api/cpu'))
    } else
      summary = summary || (offline ? window.SNAPSHOT.independent : await get('/api/independent'))
    if (n !== graphNo || key !== selection.active) return
    el('graphs').innerHTML =
      key === 'real'
        ? realView(summary.public)
        : key === 'variants'
          ? dodgeView(summary.variants)
          : cpuView(cpu)
    for (const btn of el('graphs').querySelectorAll('[data-to]'))
      btn.onclick = () => go(btn.dataset.to, JSON.parse(btn.dataset.options))
  } catch (e) {
    if (n === graphNo && key === selection.active) {
      el('graphs').innerHTML = '<div class="card empty">暂无可用的实测记录。</div>'
      el('png').hidden = true
    }
  }
}

export { chart as showBenchmark }
