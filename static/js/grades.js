import { el, offline, pct } from './ui.js'
import { get } from './client.js'
import { review, voteCount, readVotes, showCases } from './gradeReview.js'

const labels = { P0: 'P0', P1: 'P1', OTHER: '其余' }
const names = { tencent: '腾讯云', after: '本机' }
const levels = Object.keys(labels)
const systems = Object.keys(names)
const info = {
  P0: ['拦截候选', 'Block'],
  P1: ['人工复核', 'Review'],
  OTHER: ['未判为 P0 或 P1', 'Pass'],
}
const sources = {
  dialogs: ['合成对话', '这批对话自带分级标注，不能代表真实私聊。'],
  pilot: ['微博试标', '公开微博。AI 试标时隐藏了逐条预测，尚未人工确认。'],
  variants: ['变体对照', '200 组合成原句与改写，同组两条内容相关。'],
  mine: ['我的判断', '只统计你自己标过的微博。未用 AI 试标补充。'],
}
const num = (n) => n.toLocaleString('zh-CN')
const percent = (value) => (value == null ? '—' : pct(value))
const tag = (key) => `<span class="g-badge g-${key}">${labels[key]}</span>`
const row = (fields, element = 'td') =>
  '<tr>' + fields.map((x) => `<${element}>${x}</${element}>`).join('') + '</tr>'
const table = (head, rows, cls = '') =>
  `<table class="g-table ${cls}"><thead>${row(head, 'th')}</thead><tbody>${rows.map((r) => row(r)).join('')}</tbody></table>`
let data,
  scope = 'dialogs',
  omit = false,
  version = 0,
  sourceKey = 'tests'

function count(value, system, level, kind, column = 'P0') {
  if (offline || !value) return num(value)
  const caption = {
    predicted: '判为',
    correct: '判对',
    extra: '误判成',
    missed: '漏掉',
    expected: '参考为',
    cell: '参考为',
    unknown: '参考不明',
    all: '全部',
  }
  return `<button type="button" class="g-open" data-sys="${system}" data-level="${level}"
    data-kind="${kind}" data-col="${column}" aria-label="${names[system]}${caption[kind]}${labels[level]}${kind === 'cell' ? '判成' + labels[column] : ''} ${value} 条">${num(value)}</button>`
}

function picker(d) {
  const ref = d.reference
  const options = Object.entries(sources)
    .filter(([k]) => k !== 'mine' || (data.canReview && voteCount()))
    .map(
      ([k, [name]]) =>
        `<button type="button" data-scope-grade="${k}" aria-pressed="${k === scope}">${name}<small>${data.scopes[k]?.full.total || voteCount()}</small></button>`,
    )
    .join('')
  const removed = d.omitted ? ` · 已去掉参考 P2 的 ${d.omitted} 条` : ''
  const unsure = ref.UNKNOWN
    ? ` · ${count(ref.UNKNOWN, 'after', 'OTHER', 'unknown')} 条缺少上下文，未计分`
    : ''
  return `<div class="g-toolbar"><div class="g-choices" aria-label="选择分级样本">${options}</div>
    <label class="g-toggle"><input type="checkbox" id="grade-omit" ${omit ? 'checked' : ''}/>排除原标注为 P2 的消息</label></div>
    <div class="g-caption"><span><b>对比 ${num(d.n)} 条</b>${unsure}${removed}</span>
      <span>${sources[scope][1]}</span></div>`
}

function overall(d) {
  const line = systems
    .map((s) => {
      const v = d.systems[s]
      return `<div class="g-score ${s}"><span>${names[s]}</span><strong>${percent(v.accuracy)}</strong><span>${v.correct} / ${d.n} 条</span></div>`
    })
    .join('')
  return `<section class="g-overall card"><div><h2>总共判对了多少条</h2>
  <p>每条只算一次。把 P0 判成 P1 也算错。</p></div>${line}</section>`
}

function gradeCard(key, d) {
  const pair = (func) => systems.map((s) => func(d.systems[s].levels[key], s))
  const n = d.systems.after.levels[key].expected
  const line = (text, key2) => [text, ...pair((v, s) => count(v[key2], s, key, key2))]
  const bars = pair(
    (v, s) => `<div class="g-bar ${s}">
    <div class="g-track"><i style="width:${v.recall == null ? '0%' : pct(v.recall)}"></i></div><b>${percent(v.recall)}</b></div>`,
  )
  const other = key === 'OTHER'
  const source = scope === 'mine' ? '你标了' : scope === 'pilot' ? '试标' : '原标注'
  return `<section class="card g-card" data-grade="${key}">
    <div class="g-head"><h2>${tag(key)} ${info[key][0]}</h2><span>${source} ${count(n, 'after', key, 'expected')} 条</span></div>
    ${table(
      ['判定结果', '腾讯云', '本机'],
      [
        line('判为' + (other ? '其余' : ' ' + key), 'predicted'),
        line('其中判对', 'correct'),
        line(other ? 'P0/P1 判成其余' : '误判为 ' + key, 'extra'),
        line(other ? '其余判成 P0/P1' : '漏判的 ' + key, 'missed'),
        ['报出来的有多准', ...pair((v) => percent(v.precision))],
        ['该找的找全了吗', ...bars],
      ],
      'g-numbers',
    )}
    <p class="g-foot">${n ? '腾讯云按 ' + info[key][1] + ' 统计。' : '参考中没有这一级，无法计算召回率。'}</p>
    </section>`
}

function help(d) {
  const r = d.reference
  const raw = d.systems.after.raw
  const normal = data.scopes[scope].omit.systems
  const unchanged = systems
    .map((s) => {
      const m = normal[s].matrix.OTHER
      return names[s] + '把 ' + m.P0 + ' 条判为 P0，' + m.P1 + ' 条判为 P1'
    })
    .join('。')
  const normalLine = r.NONE
    ? '<div class="g-normal"><b>标为无风险的 ' + r.NONE + ' 条里</b>　' + unchanged + '。</div>'
    : ''
  const modelExtra = `本机的“其余”包括未见风险 ${raw.NONE} 条、轻微或疑似 ${raw.P2} 条、信息不足 ${raw.UNKNOWN} 条。`
  const hidden = omit && d.omitted ? '排除原标注 P2 后，看不到这些轻微内容被判重的情况。' : ''
  return `<div class="g-note"><b>“其余”包含哪些消息？</b>
    参考中有 ${r.NONE} 条无风险${omit ? '' : '和 ' + r.P2 + ' 条轻微或疑似'}。${modelExtra}信息不足并不代表安全。${hidden}
    腾讯云用 Block、Review、Pass 对照这三个等级，双方的标准可能不同。${offline ? '' : '<span class="g-click-help">点击带下划线的数字查看样本。</span>'}${normalLine}</div>`
}

function matrices(d) {
  const tables = systems
    .map((s) => {
      const m = d.systems[s].matrix
      const rows = levels.map((k) => [
        tag(k),
        ...levels.map(
          (c) =>
            `<span class="${c === k ? 'g-match' : m[k][c] ? 'g-mismatch' : 'g-empty'}">${count(m[k][c], s, k, 'cell', c)}</span>`,
        ),
      ])
      return `<section class="g-matrix ${s}"><h3>${names[s]}</h3>${table(['参考 ↓', ...levels.map((k) => '判为 ' + labels[k])], rows)}</section>`
    })
    .join('')
  const p = d.systems.after.matrix
  const k = d.reference.P0 ? 'P0' : d.reference.P1 ? 'P1' : 'OTHER'
  const targets = levels.filter((x) => x !== k)
  const explanation = `本机把 ${d.reference[k] ?? d.systems.after.levels.OTHER.expected} 条${k === 'OTHER' ? '其余' : ' ' + k} 中的 ${p[k][k]} 条判对，${targets.map((x) => p[k][x] + ' 条判为 ' + labels[x]).join('，')}。`
  return `<section class="card g-section"><h2>判错的消息去了哪里</h2>
    <p>横着读一行，绿色格子表示判对。${explanation}</p>
    <div class="g-matrices">${tables}</div></section>`
}

function jargon(d) {
  const rowset = levels.flatMap((k) =>
    systems.map((s) => {
      const v = d.systems[s].levels[k]
      return [tag(k), names[s], ...[v.precision, v.recall, v.fpr, v.fnr, v.accuracy].map(percent)]
    }),
  )
  return `<details class="card g-section g-details"><summary>查看准确率、误报率、漏报率和计算方式</summary>
    <div class="g-scroll">${table(['级别', '系统', '精确率', '召回率', '误报率', '漏报率', '单级准确率'], rowset)}</div>
    <ul><li><b>报出来的有多准</b>　精确率用判对的条数除以系统判为该级的条数。</li>
      <li><b>该找的找全了吗</b>　召回率用判对的条数除以参考中该级的条数。剩下的比例是漏报率。</li>
      <li><b>其他等级有多少被误判到这里</b>　误报率用错判进来的条数除以参考中不属于该级的条数。</li>
      <li><b>单级准确率</b>　单独回答“是不是这一级”，判对和正确排除都算对。这个等级很少时，单看准确率容易高估能力。</li></ul>
    <p>没有可用分母时显示“—”。一条 P0 若被判成 P1，会同时成为 P0 的漏判和 P1 的误判。两项不能相加计算错题总数。</p>
  </details>`
}

function volume(publicData) {
  const choices = {
    tests: '全部测试',
    primary: '公开主测试',
    social: '仅微博',
    direct: '直接攻击回复',
    fraud: '诈骗短信',
    special: '专项测试',
    dev: '全部验证',
  }
  const options = Object.entries(choices)
    .map(
      ([k, v]) =>
        `<option value="${k}" ${k === sourceKey ? 'selected' : ''}>${v} · ${num(publicData[k].n)} 条</option>`,
    )
    .join('')
  const v = publicData[sourceKey]
  const t = v.tencent,
    a = v.after
  return `<div class="row"><h2>完整数据上，各自判了多少</h2>
    <select aria-label="公开数据来源" id="grade-public">${options}</select></div>
    <p>以下分组没有统一的分级答案，只列出数量。腾讯云按 Block、Review、Pass 与本机三档对照。</p>
    ${table(
      ['系统', 'P0', 'P1', '其余'],
      [
        ['腾讯云', num(t.Block), num(t.Review), num(t.Pass)],
        ['本机', num(a.P0), num(a.P1), num(a.NONE + a.P2 + a.UNKNOWN)],
      ],
    )}
    <p>本机“其余”中，未见风险 ${num(a.NONE)} 条、轻微或疑似 ${a.P2} 条、信息不足 ${a.UNKNOWN} 条。部分分组重叠，请勿加总。</p>`
}

function original(d) {
  const t = d.systems.tencent.unfiltered,
    a = d.systems.after.unfiltered
  return `<details class="card g-section g-details"><summary>查看全部 ${num(d.total)} 条的判定数量</summary>
    <p>这里统计全部输出，包括未参与计分的记录。</p>
    ${table(
      ['系统', 'P0', 'P1', '其余'],
      [
        ['腾讯云', num(t.Block), num(t.Review), num(t.Pass)],
        ['本机', num(a.P0), num(a.P1), num(a.NONE + a.P2 + a.UNKNOWN)],
      ],
    )}
    <p>本机未见风险 ${num(a.NONE)} 条，P2 有 ${a.P2} 条，信息不足 ${a.UNKNOWN} 条。</p>
  </details>`
}

function render() {
  const d = data.scopes[scope][omit ? 'omit' : 'full']
  const box = el('grade-board')
  const body = d.n
    ? `<div class="g-cards">${levels.map((k) => gradeCard(k, d)).join('')}</div>` +
      overall(d) +
      help(d) +
      matrices(d) +
      jargon(d)
    : '<div class="card empty">当前没有可用于计分的标注，信息不足的样本不参与对错统计。</div>'
  box.innerHTML =
    picker(d) +
    body +
    original(d) +
    `<section class="card g-section" id="grade-volume">${volume(data.public)}</section>`
  box.onchange = (e) => {
    if (e.target.id === 'grade-omit') {
      omit = e.target.checked
      render()
      el('grade-omit').focus({ preventScroll: true })
    } else if (e.target.id === 'grade-public') {
      sourceKey = e.target.value
      el('grade-volume').innerHTML = volume(data.public)
      el('grade-public').focus({ preventScroll: true })
    }
  }
  box.onclick = (e) => {
    const button = e.target.closest('button')
    if (!button) return
    const a = button.dataset
    if (a.scopeGrade) {
      scope = a.scopeGrade
      render()
      return
    }
    if (a.kind) {
      showCases({
        scope,
        variant: omit ? 'omit' : 'full',
        level: a.level,
        system: a.sys,
        kind: a.kind,
        column: a.col,
      })
    }
  }
}

async function loadMine() {
  const request = ++version
  if (!data.canReview || !voteCount()) {
    delete data.scopes.mine
    if (scope === 'mine') scope = 'dialogs'
    return
  }
  const result = await get('/api/grades/mine?' + new URLSearchParams({ votes: readVotes() }))
  if (request === version) data.scopes.mine = result
}

export async function openGrades() {
  if (!data) data = offline ? window.SNAPSHOT.grades : await get('/api/grades')
  el('grade-download').hidden = offline
  el('grade-blind').hidden = !data.canReview
  if (data.canReview) {
    await loadMine()
    el('grade-blind').onclick = () =>
      review(async (compare) => {
        await loadMine()
        if (compare && voteCount()) {
          scope = 'mine'
          omit = false
        }
        render()
      })
  }
  render()
}
