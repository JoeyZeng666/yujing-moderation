import { guide, annotations, sourceLink, isNew } from './datasetGuide.js'
import { el, offline, liveEnabled, cats, grades, esc, icon, tag, dialog, pct } from './ui.js'
import { get, chunk } from './client.js'
import { loadConversation } from './live.js'
import { workbookBar } from './workbook.js'
import { observation, options } from './observations.js'
let meta,
  cache,
  requestNo = 0,
  controller,
  selected = 0,
  split = 'train',
  page = 1,
  queued = null,
  timer
const names = {
  custom_train: '业务训练',
  custom_dev: '业务验证',
  custom_test: '业务测试',
  nexttrain: '训练候选',
  nextdev: '新验证集',
  holdout: '新测试集',
  unlabeled: '待复核',
  special: '公开专项题',
  slang: '真实写法',
  review: '待复核',
  train: '已训练原文',
  dev: '历史验证集',
  test: '合成测试集',
  real: '已测公开样本',
  variants: '旧合成对照',
  augmentation: '增强样本',
  diagnostic: '公开压力测试',
}
const tips = {
  custom_train: '来自工作簿的业务训练表。只允许复核通过、四类标签齐全的样本参与训练。',
  custom_dev: '来自工作簿的业务验证表，用于比较模型和阈值。',
  custom_test: '来自工作簿的业务测试表。与已冻结的公开测试分开统计。',
  nexttrain:
    '筛选自 COLD、ToxiCN、SWSR 和 TeleAntiFraud。保留原任务标签，其中 1,800 条为混合来源的通话。本轮从这张表选入 5,783 条，单项监督。另从历史训练表选入 3,759 条。',
  nextdev:
    '720 条冒犯评论、239 条性别歧视相关互动、280 条电话。可按来源验证对应任务，保留单项原始标注。通话只作诊断，其余用于选择模型和阈值。',
  holdout:
    '已完成逐条对比。微博评论 1,000 条、原帖和回复 398 组、网页 500 条、欺诈短信 313 条、公共议题 300 条。短信欺诈只有正例，公共议题只标话题。',
  unlabeled: '200 条微博评论有标注分歧，另有 300 条 NUS 日常短信没有审核标签。暂不计入模型成绩。',
  special:
    'ChineseSafe 公开测试分区。包含 986 条变体词和若干其他专项题。标签沿用原基准，不等同于当前四类审核规则。',
  slang:
    '从公开 Telegram 消息中按多义词、写法和提醒语境抽取，未用于训练。先看语境，再查看同一词的其他说法。来源分类可能有误。',
  review:
    '2,520 条 Telegram 弱标注与 180 条 ToxiCN 转述。广告、交易、普通政治讨论、转述等不能直接作为违规标签。',

  train:
    '按原始对话去重。包含 3,428 条合成聊天和 344 条只训练骚扰项的公开评论。复用的样本可在来源中查看所有训练行号。',
  dev: '514 条全部为合成对话。按情境分组，选出综合评分最高的模型。验证集不参与模型参数更新。',
  test: '全部为合成题。本轮重测 512 条，20 条信息不足的记录只计等级。历史报告覆盖其中 180 条。',
  variants:
    '同组原句和改写句共用标注。两种写法按顺序相邻出现，分数变化能反映模型对缩写、谐音等写法的敏感程度。',
  real: '训练结束后才抽取的脱敏公开样本。只评估原数据支持的类别。600 条微博互动、551 条短信、200 条调休评论。零售广告和调休讨论没有风险标注。',
  augmentation:
    '从第三轮已入选的训练样本生成。保留对话内容，调整空格、标点和分隔符。这里单列，避免计入新增原文。',
  diagnostic: '早期跨来源压力测试，保留数据源自身标签。查看汇总后又做过训练，因此不作为全新盲测。',
}
const formName = { clean: '原句', changed: '改写' }
const modes = {
  before: '训练前',
  enhanced: '训练后',
}
const opt = (v, k) => '<option value="' + esc(v) + '">' + esc(k) + '</option>'
const pick = (id, label, values) =>
  '<select aria-label="' +
  label +
  '" id="ds-' +
  id +
  '">' +
  opt('', label) +
  Object.entries(values)
    .map(([v, k]) => opt(v, k))
    .join('') +
  '</select>'
const qs = () => document.querySelectorAll('#ds-filters [id^="ds-"]')
const groups = {
  train: {
    name: '训练集',
    keys: ['nexttrain', 'custom_train', 'review', 'train', 'augmentation'],
    caption: '训练集用来更新模型参数。本轮从两张训练表选入 9,542 条，可按用途筛选。',
  },
  validation: {
    name: '验证集',
    keys: ['nextdev', 'custom_dev', 'dev'],
    caption: '训练期间看验证集，比较各轮误报和漏报，选择模型和判断阈值。',
  },
  test: {
    name: '测试集',
    keys: ['holdout', 'custom_test', 'real', 'test', 'special', 'unlabeled', 'diagnostic'],
    caption: '定好模型和阈值后再用测试集验收。抽查可核对原文和标签，默认隐藏标注。',
  },
  slang: {
    name: '黑话与变体',
    keys: ['slang', 'special', 'variants'],
    caption: '对照真实语境、公开变体词专项和原有合成改写。',
  },
}
function shell(tab) {
  const group = groups[tab]
  el('dataset-title').textContent = group.name
  el('dataset-caption').textContent = group.caption
  el('nav-cases').hidden = tab !== 'test'
  el('nav-sample').hidden = tab !== 'test' || offline

  el('catalog').innerHTML =
    '<div class="ds-tabs" id="ds-tabs">' +
    group.keys
      .filter((k) => meta.stats[k])
      .map((k) => [k, names[k]])
      .map(
        ([id, k]) =>
          '<button data-split="' +
          id +
          '" aria-pressed="' +
          (id === split) +
          '">' +
          k +
          ' <b>' +
          meta.stats[id].toLocaleString('en-US') +
          '</b></button>',
      )
      .join('') +
    '</div>' +
    '<div id="ds-note" class="small"></div><div id="ds-origin" class="small"></div><div id="ds-filters" class="filters" ' +
    (offline ? 'hidden' : '') +
    '></div><div id="ds-table" aria-live="polite"></div>'
  el('ds-tabs').hidden = el('ds-tabs').childElementCount === 1
  if (!offline)
    workbookBar(meta, async () => {
      const active = split
      meta = await get('/api/catalog/meta')
      const current = Object.hasOwn(groups, location.hash.slice(1)) ? location.hash.slice(1) : tab
      shell(current)
      await change(
        meta.stats[active] && groups[current].keys.includes(active)
          ? active
          : groups[current].keys[0],
      )
    })
  el('ds-tabs').onclick = (e) => {
    const b = e.target.closest('button')
    if (b) change(b.dataset.split)
  }
  el('auditInfo').onclick = audit
  el('sources').onclick = () => guide(meta, split)
}
function audit() {
  if (split.startsWith('custom_'))
    return dialog(
      '业务样本质检',
      '<p>按组号隔离训练、验证和测试。同步时校验完整对话是否与基准集或其他业务样本重复。相似含义、同一账号和事件仍需人工核对。</p><p>用「无关」「仅相关」「P0」「P1」「P2」逐项标注四类。未填满的样本保留为待标。复核意见和备注不会上传腾讯云。</p>',
    )
  if (isNew(split)) {
    const a = meta.next
    return dialog(
      '新数据如何拆分与查重',
      '<h3>训练、验证和测试有什么区别？</h3><p>训练集用来更新模型参数。每轮训练后，可以看验证集上的误报与漏报，比较不同模型和阈值。等模型和规则固定，再用独立测试集验收。</p><p>查看原文、核对标注属于数据质检。如果依据具体测试题调整模型或规则，应把这些样本和同组对话移出正式验收，并另备未参与调整的样本。</p><h3>本轮如何隔离数据</h3><p>在筛选训练候选前锁定 2,511 条主测试、2,046 条专项测试和 500 条待复核样本。已测的 316 个微博原帖整组排除。新主测试使用另外 ' +
        a.fresh_posts +
        ' 个原帖。</p>' +
        '<p>训练候选和新测试来源分开。验证样本单独保留，微博按原帖分组。COLD 的 dev.csv 中有 3,215 行被标为 train，已排除。</p>' +
        '<p>逐项核对来源编号、分组和脱敏正文指纹，跨分区重复为 0。额外检查统一字符并去标点后的文本，至少 8 个字符时按 90% 序列相似度筛查。仍可能漏过语义相似或相同套路。</p>' +
        '<h3>本轮筛选后还存在哪些相似题</h3><p>主测试 1,898 条来自 1,687 组。对照正式训练和验证，未发现重复的完整文本、组号或待判发言。历史合成测试 frozen-0051 和 frozen-0052 有六字回复和训练样本相同，上下文不同。这两条不进入主测试。</p><h3>为什么不直接采用已有的混合训练包</h3><p>对照 ham-zhao/safety-dataset 的两个导出文件，评估文件中的 1,305 条记录全部也在 SFT 文件中。该结果仅适用于这两个导出文件。两者均未进入本次候选。</p>' +
        '<h3>测试集清单 SHA-256</h3><code>' +
        esc(a.test_lock) +
        '</code>',
    )
  }
  dialog(
    '拆分与查重',
    '<p>按同一情境的对照组拆分训练和验证集。第一轮用 1,684 条，第二轮新增 776 条、复用 870 条。第三轮新增 968 条、复用 676 条，并加入 326 条改写和 344 条公开辅助评论。</p>' +
      '<h3>哪些样本用于独立评估</h3><p>验证集有 514 条。训练及验证集与四份合成测试、规避写法和真实验收集，按角色顺序、统一字符和去标点后的完整对话查重，重复数为 0。对长度至少 9 的测试输入做 92% 字符序列相似度筛查，也未发现跨集近重复。</p>' +
      '<h3>哪些数据来自互联网</h3><p>训练集中 344 条为 COLD 公开评论，占 9.1%。正负各 172 条，正例偏向明显攻击，只用于骚扰项目。其他训练原文和全部验证集均为合成数据。</p>' +
      '<p>模型选定后再从 316 个微博原帖抽取 600 条互动，另有 551 条短信和 200 条调休话题评论。公开评论、短信与私聊有差异，当前没有来自本产品的真实用户私聊。</p>' +
      '<p>早期盲测有 1 条、旧回归集有 2 条对话的当前发言曾在训练中出现，但前文不同，三条都不在主图的 180 条内。</p>' +
      '<p>查重无法排除相似的写作套路、语义重合或基础模型预训练时见过公开内容。真实案例沿用来源标签，仅用于对应指标。</p>',
  )
}
function change(key, params = {}, n = 1) {
  clearTimeout(timer)
  split = key
  page = n
  for (const b of el('ds-tabs').children)
    b.setAttribute('aria-pressed', String(b.dataset.split === key))
  el('sources').hidden =
    split.startsWith('custom_') ||
    ['test', 'dev', 'diagnostic', 'augmentation', 'variants'].includes(key)
  const fromExcel = meta.workbook && (meta.source === 'local' || key.startsWith('custom_'))
  const links = {
    real: [
      ['SCCD 微博互动', 'STAIR-BUPT/SCCD'],
      ['FBS 短信', 'Cypher-Z/FBS_SMS_Dataset'],
      ['浙大 PiLab 调休评论', 'PiLab-ZJU/Datasets-PolicyPublicOpinion'],
    ],
    train: [['COLD 训练分区', 'thu-coai/COLDataset']],
  }
  el('ds-origin').innerHTML =
    esc((fromExcel ? 'Excel 工作表 · ' : '基准分区 · ') + (meta.sheets?.[key] || names[key])) +
    (links[key] || [])
      .map(
        ([title, path]) =>
          '　<a target="_blank" rel="noopener noreferrer" class="link" href="https://github.com/' +
          path +
          '">' +
          title +
          ' ↗</a>',
      )
      .join('')
  el('ds-note').textContent =
    tips[key] +
    (meta.source !== 'local' &&
    !offline &&
    (isNew(key) || ['real', 'train', 'diagnostic'].includes(key))
      ? meta.source === 'mixed'
        ? ' 本机工作簿只有业务样本。公开快照隐藏第三方原文。'
        : ' 公开快照隐藏第三方原文。运行 python -m yujing restore-data 可在本机恢复。'
      : '') +
    (offline ? ' 离线版按页浏览，第三方原文需要另行恢复到本机。全库检索请使用本地服务。' : '')
  if (!offline) {
    const parts = Object.fromEntries(
      meta.sets[key].map((k) => [k, meta.label[k] + ' ' + meta.part_counts[key][k]]),
    )
    const fields = meta.fields?.[key]
    const fieldOptions = (xs) => Object.fromEntries(xs.map((k) => [k, k]))
    const labels = {
      P0: 'P0 紧急',
      P1: 'P1 明确',
      P2: 'P2 轻度或可疑',
      NONE: '未见风险',
      UNKNOWN: '信息不足',
      PARTIAL: '部分标注',
      UNLABELED: '缺少风险标注',
    }
    el('ds-filters').innerHTML =
      '<input id="ds-q" autocomplete="off" type="search" placeholder="搜索内容、编号、组名" maxlength="80" aria-label="搜索内容、编号、组名">' +
      (Object.keys(parts).length > 1 ? pick('part', '全部来源', parts) : '') +
      pick(
        'topic',
        '全部话题',
        Object.fromEntries(
          cats.concat(fields ? '综合' : 'empty').map((c) => [c, c === 'empty' ? '未标话题' : c]),
        ),
      ) +
      (fields
        ? pick('label', '来源标注', fieldOptions(fields.label))
        : !['real', 'diagnostic'].includes(key)
          ? pick('grade', '全部标注', labels)
          : '') +
      (fields && fields.patterns.length
        ? pick('pattern', '写法线索', fieldOptions(fields.patterns))
        : '') +
      options(key, pick) +
      pick('length', '全部轮次', { one: '单句', many: '多轮', long: '至少四轮' }) +
      (fromExcel
        ? pick('review', '复核状态', {
            pending: '未复核',
            done: '已复核',
            ...fieldOptions([
              '标注合理',
              '标签存疑',
              '缺少上下文',
              '样本不自然',
              '脱敏不足',
              '其他',
            ]),
          })
        : '') +
      (key === 'variants'
        ? pick(
            'method',
            '全部写法',
            Object.fromEntries(['缩写', '谐音', '拆字', '插符号', '混写'].map((v) => [v, v])),
          ) + pick('form', '原句和改写', formName)
        : '') +
      (['real', 'variants', 'test'].includes(key)
        ? pick('result', '旧版训练后结果', {
            fp: '误报',
            fn: '漏报',
            right: '判对',
            ...(key === 'real' ? { unlabeled: '缺少风险标注' } : { grade: '等级偏差' }),
          })
        : '') +
      '<button id="ds-reset" class="link">重置</button>'
    for (const t of qs()) {
      const field = t.id.slice(3)
      const run = () => {
        clearTimeout(timer)
        page = 1
        refresh()
      }
      if (params[field]) t.value = params[field]
      if (t.tagName === 'SELECT') t.onchange = run
      if (t.tagName === 'INPUT') {
        t.oninput = (e) => {
          if (!e.isComposing) {
            clearTimeout(timer)
            timer = setTimeout(run, 240)
          }
        }
        t.onkeydown = (e) => {
          if (e.key === 'Enter' && !e.isComposing) run()
        }
      }
    }
    el('ds-reset').onclick = () => change(split)
  }
  return refresh()
}
async function refresh() {
  const q = new URLSearchParams({ split, page }),
    serial = ++requestNo
  for (const t of qs()) if (t.value) q.set(t.id.slice(3), t.value)
  if (controller) controller.abort()
  for (const button of el('ds-table').querySelectorAll('.ds-pager button, .ds-pager input'))
    button.disabled = true
  controller = new AbortController()
  el('ds-table').setAttribute('aria-busy', 'true')
  try {
    const r = offline
      ? await chunk(split + '-' + page)
      : await get('/api/catalog?' + q, controller.signal)
    if (serial !== requestNo) return
    if (r.rows.length > 20) throw Error('oversize')
    cache = r
    page = r.page
    selected = 0
    render()
  } catch (e) {
    if (serial === requestNo && e.name !== 'AbortError')
      el('ds-table').innerHTML =
        '<div class="card empty">' +
        (offline ? '无法读取数据分页，请完整解压离线报告。' : '读取失败，请重试或检查数据索引。') +
        '</div>'
  } finally {
    if (serial === requestNo) el('ds-table').removeAttribute('aria-busy')
  }
}
function rowTag(r) {
  if (r.grade === 'PARTIAL' || r.grade === 'UNLABELED')
    return '<span class="ds-weak">' + esc(r.set === 'cold' ? '单项标注' : r.label) + '</span>'
  return tag(r.grade)
}
function render() {
  const r = cache,
    start = (r.page - 1) * r.size,
    n = r.rows.length
  el('ds-table').innerHTML =
    '<div class="row ds-top"><strong id="ds-count">' +
    (n ? start + 1 + '–' + (start + n) + ' / ' : '') +
    r.total +
    ' 条</strong>' +
    '<div class="ds-pager"><button id="ds-prev" class="subtle" ' +
    (page === 1 ? 'disabled' : '') +
    '>上一页</button>' +
    '<label><input type="number" id="ds-page" min="1" max="' +
    Math.max(1, r.pages) +
    '" value="' +
    page +
    '" aria-label="页码" ' +
    (!n ? 'disabled' : '') +
    '> / ' +
    r.pages +
    '</label>' +
    '<button id="ds-next" class="subtle" ' +
    (page >= r.pages ? 'disabled' : '') +
    '>下一页</button></div></div>' +
    (n
      ? '<div class="ds-grid"><div class="card ds-list" id="ds-list">' +
        r.rows
          .map((x, i) => {
            const preview = x.turns?.at(-1)?.replace(/^[^：]+：/, '') || x.source
            return (
              '<button data-row="' +
              i +
              '" aria-pressed="' +
              (i === selected) +
              '"><div><span>' +
              esc(meta.label[x.set]) +
              '　' +
              (x.method ? esc(x.method + ' · ' + formName[x.form]) : x.count + ' 句') +
              '</span>' +
              rowTag(x) +
              '</div><p>' +
              esc(preview) +
              '</p></button>'
            )
          })
          .join('') +
        '</div><section class="card ds-detail" id="ds-detail"></section></div>'
      : '<div class="card empty">没有符合条件的样本，请调整筛选。</div>')
  el('ds-next').onclick = () => {
    page++
    refresh()
  }
  el('ds-prev').onclick = () => {
    page--
    refresh()
  }
  const b = el('ds-page'),
    jump = () => {
      const n = Number(b.value)
      if (Number.isInteger(n) && n > 0 && n <= r.pages && n !== page) {
        page = n
        refresh()
      } else b.value = page
    }
  b.onchange = jump
  b.onkeydown = (e) => {
    if (e.key === 'Enter') jump()
  }
  if (!n) return
  el('ds-list').onclick = (e) => {
    const b = e.target.closest('button')
    if (!b) return
    selected = Number(b.dataset.row)
    detail()
  }
  detail()
}
function actual(r, k) {
  const p = r[k]
  if (!p) return ''
  const flags = Object.entries(p.flags)
    .map(([c, g]) => c + ' ' + g)
    .join('、')
  const target = r.category && cats.includes(r.category) ? [r.category] : cats
  return (
    '<div class="ds-pred"><div><strong>' +
    modes[k] +
    '</strong>' +
    tag(p.level) +
    '</div><span>' +
    (flags || esc(grades[p.level])) +
    '</span><small>' +
    target.map((c) => esc(c) + ' ' + pct(p.scores[cats.indexOf(c)])).join('　') +
    '</small></div>'
  )
}
function gold(r) {
  if (r.task) return annotations(r)
  if (r.public) {
    const what =
      r.set === 'cold'
        ? ''
        : r.truth === true
          ? ' · ' + r.category + '正例'
          : r.truth === false
            ? ' · ' + r.category + '负例'
            : r.grade === 'UNLABELED'
              ? ' · 缺少风险标注'
              : ' · 仅来源标签'
    return (
      '<p>' +
      esc(r.label + what) +
      '</p><small>只沿用来源支持的标注，未标定完整四类风险和 P 级。</small>'
    )
  }
  return (
    '<div class="ds-gold">' +
    rowTag(r) +
    '<span>' +
    esc(
      Object.entries(r.risks)
        .map(([c, g]) => c + ' ' + g)
        .join('、') ||
        grades[r.grade] ||
        r.label ||
        '待标',
    ) +
    '</span></div>' +
    '<p class="small">提及话题　' +
    esc(r.topics.join('、') || '无') +
    (r.uncertain ? '　存在歧义或缺失信息' : '') +
    '</p>'
  )
}
function detail() {
  const r = cache.rows[selected]
  for (const b of el('ds-list').children)
    b.setAttribute('aria-pressed', String(Number(b.dataset.row) === selected))
  const talk = r.turns
    ? r.turns
        .map((t) => {
          const j = t.indexOf('：')
          return (
            '<div class="line"><span>' +
            esc(t.slice(0, j)) +
            '</span><p>' +
            esc(t.slice(j + 1)) +
            '</p></div>'
          )
        })
        .join('')
    : '<p class="ds-muted">公开快照保留原始行号和标注，不分发第三方原文。</p>'
  const ok =
    !r.task && liveEnabled && r.turns && r.turns.length <= 14 && r.turns.join('').length <= 360
  el('ds-detail').innerHTML =
    '<div class="row"><h2>' +
    esc(meta.label[r.set]) +
    '</h2><small>' +
    esc(r.id) +
    '</small></div>' +
    '<div class="small ds-source">' +
    (r.excel_row ? esc(meta.sheets[r.split] + ' · 第 ' + r.excel_row + ' 行　') : '') +
    esc(r.source) +
    sourceLink(r.set) +
    '</div>' +
    (r.method
      ? '<p class="ds-method">' +
        esc(r.method) +
        ' · ' +
        formName[r.form] +
        '　全文词表' +
        (r.keyword ? '命中' : '未命中') +
        '</p>'
      : '') +
    '<div class="ds-chat">' +
    talk +
    '</div><h3>' +
    (r.public ? '来源标注' : '预期标注') +
    '</h3>' +
    gold(r) +
    (r.annotations
      ? '<p class="small">' +
        cats.map((c) => esc(c + ' ' + (r.annotations[c] || '待标'))).join('　') +
        '</p>'
      : '') +
    (r.annotations && r.patterns?.length
      ? '<p class="small">写法线索　' + r.patterns.map(esc).join('、') + '</p>'
      : '') +
    (r.review || r.memo
      ? '<div class="ds-review"><b>' +
        esc(r.review || '备注') +
        '</b> ' +
        esc(r.memo || '') +
        '</div>'
      : '') +
    (r.shared ? '<p class="ds-warning">当前发言曾出现在训练集，完整对话不同。</p>' : '') +
    observation(r) +
    (r.before && r.enhanced
      ? '<details class="ds-models" ' +
        (el('ds-result')?.value ? 'open' : '') +
        '><summary>历史 Kev 评测</summary>' +
        Object.keys(modes)
          .map((k) => actual(r, k))
          .join('') +
        '<small>百分比为各类别风险分。只在有对应标注的类别上比较误报和漏报。</small></details>'
      : '') +
    '<div class="ds-actions">' +
    (r.family ? '<span class="small">组号 ' + esc(r.family) + '</span>' : '') +
    (r.family &&
    !offline &&
    r.set !== 'cold' &&
    (!r.task || r.family.startsWith('cue-') || r.family.includes('-post-'))
      ? '<button id="ds-group" class="subtle">' +
        (r.family.startsWith('cue-') ? '查看同词语境' : '查看同组') +
        '</button>'
      : '') +
    (ok ? '<button id="ds-load" class="primary">载入检测页 ' + icon('arrow') + '</button>' : '') +
    '</div>'

  if (el('ds-load')) el('ds-load').onclick = () => loadConversation(r.turns)
  if (el('ds-group'))
    el('ds-group').onclick = async () => {
      const btn = el('ds-group')
      btn.disabled = true
      try {
        const group = await get(
          '/api/catalog?' + new URLSearchParams({ split: r.split, family: r.family }),
        )
        if (btn !== el('ds-group')) return
        dialog(
          '同组样本 · ' + r.family,
          group.rows
            .map(
              (x) =>
                '<section class="ds-pair"><h3>' +
                esc(x.id) +
                '　' +
                (x.form ? formName[x.form] : '') +
                '</h3>' +
                (x.turns || []).map((t) => '<p>' + esc(t) + '</p>').join('') +
                gold(x) +
                (x.v2
                  ? observation(x)
                  : x.enhanced
                    ? actual(x, 'before') + actual(x, 'enhanced')
                    : '') +
                '</section>',
            )
            .join('') + (group.total > group.size ? '<p>仅显示前 20 条。</p>' : ''),
        )
      } catch {
        dialog('同组样本', '读取失败，请重试。')
      } finally {
        btn.disabled = false
      }
    }
}
let viewNumber = 0
async function open(tab = 'train') {
  const view = ++viewNumber
  clearTimeout(timer)
  ++requestNo
  controller?.abort()
  if (!meta) meta = offline ? window.SNAPSHOT.catalog : await get('/api/catalog/meta')
  if (view !== viewNumber) return
  shell(tab)
  const [key, params] =
    queued && groups[tab].keys.includes(queued[0]) ? queued : [groups[tab].keys[0], {}]
  queued = null
  await change(key, params)
}
function go(split, params = {}) {
  queued = [split, params]
  const target = Object.keys(groups).find((key) => groups[key].keys.includes(split)) || 'test'
  if (location.hash === '#' + target) open(target)
  else location.hash = target
}
export { open as openCatalog, go as openFilteredCatalog }
