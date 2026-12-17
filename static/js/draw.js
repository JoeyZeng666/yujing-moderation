import { el, esc, dialog } from './ui.js'
import { pasteField } from './workbook.js'
import { get } from './client.js'
let response,
  serial = 0
const notes = new Map()
async function exportNotes() {
  const lines = [
    ['工作表', 'Excel 行号', '样本编号', '备注'],
    ...Array.from(notes.values()).map((item) => [item.sheet, item.row, item.id, item.note]),
  ]
  const text = lines.map((line) => line.map(pasteField).join('\t')).join('\r\n')
  try {
    await navigator.clipboard.writeText(text)
    el('save-notes').textContent = '已复制 ' + notes.size + ' 条'
  } catch {
    dialog(
      '复制到 Excel',
      '<p>复制下方内容，按编号核对工作表里的备注。</p><pre id="review-clipboard"></pre>',
    )
    el('review-clipboard').textContent = text
  }
}
function addNote(i, value) {
  const r = response.rows[i]
  if (!value.trim()) notes.delete(r.id)
  else
    notes.set(r.id, {
      id: r.id,
      sheet: { holdout: '测试集', slang: '黑话与变体', unlabeled: '标注分歧与待标' }[r.split],
      row: r.excel_row,
      note: value.trim(),
    })
  el('save-notes').disabled = !notes.size
  el('save-notes').textContent = '复制意见' + (notes.size ? ' · ' + notes.size : '')
}
function panel(r, i) {
  const talk = r.turns
    ? r.turns
        .map(
          (t) =>
            '<div class="line"><span>' + esc(t[0]) + '</span><p>' + esc(t.slice(2)) + '</p></div>',
        )
        .join('')
    : '<p class="small">当前是公开索引。使用 python -m yujing restore-data 恢复本地脱敏文本。</p>'
  return (
    '<section class="card sample-card"><div class="row"><strong>' +
    (i + 1).toString().padStart(2, '0') +
    '</strong><small>' +
    r.count +
    ' 条消息</small></div>' +
    '<div class="sample-talk">' +
    talk +
    '</div>' +
    '<details><summary>查看来源和标注</summary><div class="small">' +
    esc([r.task, r.label].join(' · ')) +
    '</div><p class="small">' +
    esc(r.source) +
    '　' +
    esc(r.id) +
    (r.excel_row ? '　Excel 第 ' + r.excel_row + ' 行' : '') +
    '</p>' +
    (r.review || r.memo
      ? '<p class="small">' + esc([r.review, r.memo].filter(Boolean).join(' · ')) + '</p>'
      : '') +
    '</details>' +
    '<input type="text" autocomplete="off" maxlength="400" data-note="' +
    i +
    '" aria-label="第 ' +
    (i + 1) +
    ' 条意见" placeholder="记下你的意见，例如缺前文、标注有误" value="' +
    esc(notes.get(r.id)?.note || '') +
    '"></section>'
  )
}
async function load(pool, n) {
  const request = ++serial
  el('sample-grid').setAttribute('aria-busy', 'true')
  el('draw-prev').disabled = el('draw-next').disabled = true
  try {
    const data = await get('/api/draw?' + new URLSearchParams({ pool, round: n }))
    if (request !== serial) return
    response = data
    el('draw-pool').value = pool
    el('sample-grid').innerHTML = data.rows.map(panel).join('')
    el('draw-count').textContent =
      '第 ' + n + ' / ' + data.rounds + ' 组 · 本组 ' + data.rows.length + ' 条'
    el('draw-prev').disabled = n <= 1
    el('draw-next').disabled = n >= data.rounds
    el('reveal').textContent = '全部揭晓'
    el('draw-source').textContent =
      pool === 'all' && n === 1
        ? '首组按来源和标签分层随机抽取，使用固定种子 20261217。含 3 组微博互动和 7 条单句。'
        : '同一分组内按固定随机顺序浏览，换组不重复。筛选不同来源时可能再次看到同一条。'
    window.scrollTo(0, 0)
  } catch {
    if (request === serial)
      el('sample-grid').innerHTML =
        '<div class="card empty">本组暂时无法打开，请检查数据索引。</div>'
  } finally {
    if (request === serial) el('sample-grid').removeAttribute('aria-busy')
  }
}
export async function openDraw() {
  if (!response) {
    el('draw-pool').onchange = (e) => load(e.target.value, 1)
    el('draw-next').onclick = () => load(response.pool, response.round + 1)
    el('draw-prev').onclick = () => load(response.pool, response.round - 1)
    el('reveal').onclick = () => {
      const details = Array.from(document.querySelectorAll('#sample-grid details'))
      const open = details.some((d) => !d.open)
      details.forEach((d) => (d.open = open))
      el('reveal').textContent = open ? '收起标注' : '全部揭晓'
    }
    el('sample-grid').oninput = (e) => {
      if (e.target.matches('[data-note]')) addNote(Number(e.target.dataset.note), e.target.value)
    }
    el('save-notes').onclick = exportNotes
    await load('all', 1)
  }
}
