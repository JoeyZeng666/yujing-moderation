import { el, esc, dialog } from './ui.js'
import { get } from './client.js'

const key = 'yujing-grade-pilot-e693ed7d'
const emptyVotes = '-'.repeat(300)
const choices = [
  ['0', 'P0 拦截候选'],
  ['1', 'P1 人工复核'],
  ['2', 'P2 轻微'],
  ['n', '无风险'],
  ['u', '信息不足'],
]
const gradeName = {
  P0: 'P0',
  P1: 'P1',
  OTHER: '其余',
  P2: 'P2 · 轻微',
  UNKNOWN: '信息不足',
  NONE: '无风险',
  Block: 'Block · P0',
  Review: 'Review · P1',
  Pass: 'Pass · 其余',
}
const votes = [...loadVotes()]
let serial = 0

function loadVotes() {
  try {
    const saved = sessionStorage.getItem(key)
    if (typeof saved === 'string' && /^[-012nu]{300}$/.test(saved)) return saved
  } catch {
    /* Browser storage is optional. */
  }
  return emptyVotes
}
export const readVotes = () => votes.join('')
export const voteCount = () => votes.filter((x) => x !== '-').length
function storeVotes() {
  try {
    sessionStorage.setItem(key, readVotes())
  } catch {
    /* Keep the in-memory marks available for this page. */
  }
}

function text(turns) {
  if (!turns) return '<p class="small">当前是公开索引，正文仅在已还原语料的本机可见。</p>'
  return `<div class="g-dialogue">${turns
    .map((line, i) => `<div class="${i === turns.length - 1 ? 'g-last' : ''}">${esc(line)}</div>`)
    .join('')}</div>`
}
function panel() {
  if (!el('dialog').open) return null
  return el('grade-dialog')
}

function resultCard(r) {
  return `<div class="g-example"><small>${r.position ? '试标序号 ' + r.position + ' · ' : ''}${esc(r.id)}</small>
    ${text(r.turns)}
    <div class="g-result"><b>参考　${gradeName[r.grade]}</b>
      <span>腾讯云　${gradeName[r.values.tencent]}</span><span>本机　${gradeName[r.values.after]}</span></div>
    ${r.reason ? `<small>AI 试标依据　${esc(r.reason)}</small>` : ''}</div>`
}

function reviewCard(r) {
  const pos = r.position
  return `<div class="g-example"><small>第 ${pos} 条</small>${text(r.turns)}
    <div class="g-votes" role="group" aria-label="给第 ${pos} 条分级">
      ${choices
        .map(
          ([val, label]) =>
            `<button type="button" aria-pressed="${votes[pos - 1] === val}" data-position="${pos}" data-vote="${val}">${label}</button>`,
        )
        .join('')}
    </div></div>`
}

function pager(d) {
  return `<div class="g-pager"><span>第 ${d.page} / ${d.pages} 页 · 共 ${d.total} 条</span>
    <button type="button" class="subtle" data-page="${d.page - 1}" ${d.page <= 1 ? 'disabled' : ''}>上一页</button>
    <button type="button" class="subtle" data-page="${d.page + 1}" ${d.page >= d.pages ? 'disabled' : ''}>下一页</button></div>`
}

async function loadPage(filter, page, finish) {
  const root = panel()
  if (!root) return
  const request = ++serial
  const blind = Boolean(finish)
  const params = new URLSearchParams({ ...filter, page })
  if (filter.scope === 'mine') params.set('votes', readVotes())
  root.innerHTML = '<p>正在载入…</p>'
  try {
    const d = await get('/api/grades/' + (blind ? 'blind' : 'cases') + '?' + params)
    if (request !== serial || root !== panel()) return
    const head = blind
      ? `<p class="small">结合上文，只判断最后一位发言人的行为。重复点击可撤销。分级只在本标签页保留，统计仅发给本机。不会修改 Excel 或训练数据。</p>
       <div class="g-pager g-sticky"><b id="grade-done">已判断 ${voteCount()} 条</b>
        <button id="grade-reset" class="subtle" type="button">清空我的判断</button>
        <button id="grade-mine" class="subtle" type="button" ${voteCount() ? '' : 'disabled'}>按我的判断对比</button></div>`
      : '<p class="small">多轮内容中，蓝色为当前发言。腾讯云显示原始建议及对照级别。</p>'
    root.innerHTML =
      head +
      pager(d) +
      d.rows.map(blind ? reviewCard : resultCard).join('') +
      (d.rows.length > 2 ? pager(d) : '')
    el('dialog').scrollTop = 0
    root.onclick = (e) => {
      const b = e.target.closest('button')
      if (!b) return
      if (b.dataset.page) return loadPage(filter, +b.dataset.page, finish)
      if (!blind) return
      if (b.id === 'grade-mine') return finish(true)
      if (b.id === 'grade-reset') {
        if (!voteCount() || !window.confirm('清空这个标签页里已完成的全部个人分级？')) return
        votes.fill('-')
        storeVotes()
        return loadPage(filter, 1, finish)
      }
      if (!b.dataset.vote) return
      const index = Number(b.dataset.position) - 1
      votes[index] = votes[index] === b.dataset.vote ? '-' : b.dataset.vote
      for (const item of b.parentElement.querySelectorAll('button')) {
        item.setAttribute('aria-pressed', String(votes[index] === item.dataset.vote))
      }
      storeVotes()
      el('grade-done').textContent = `已判断 ${voteCount()} 条`
      el('grade-mine').disabled = !voteCount()
    }
  } catch {
    if (request === serial && root === panel())
      root.innerHTML = '<p>暂时无法读取这组记录，请检查本机数据索引。</p>'
  }
}

export function showCases(filter) {
  const sys = filter.system === 'after' ? '本机' : '腾讯云'
  const label = gradeName[filter.level]
  const title = {
    predicted: `${sys}判为 ${label}`,
    correct: `${sys}判对的 ${label}`,
    extra: `${sys}误判成 ${label}`,
    missed: `${sys}漏判的 ${label}`,
    expected: `参考为 ${label}`,
    unknown: '参考信息不足',
    cell: `参考 ${label} · ${sys}判为 ${gradeName[filter.column]}`,
  }
  dialog(title[filter.kind], '<div id="grade-dialog"></div>')
  loadPage(filter, 1)
}

export function review(onFinish) {
  let compare = false
  const modal = el('dialog')
  modal.addEventListener(
    'close',
    async () => {
      try {
        await onFinish(compare)
      } catch {
        dialog('未能重新统计', '<p>你的判断仍然保留，请稍后重新打开分级对比。</p>')
      }
    },
    { once: true },
  )
  dialog('微博盲评 · 只看对话', '<div id="grade-dialog"></div>')
  const next = votes.indexOf('-')
  loadPage({}, next < 0 ? 1 : Math.floor(next / 10) + 1, (go) => {
    compare = go
    modal.close()
  })
}
