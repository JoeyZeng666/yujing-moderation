import { el } from './ui.js'

export function workbookBar(meta, refresh) {
  const b = el('excel-sync')
  const info = el('excel-info')
  const bar = el('excel-bar')
  bar.hidden = !meta.can_sync && !meta.excel_error && !meta.workbook
  b.hidden = !meta.can_sync
  if (bar.hidden) return
  const count = Object.values(meta.workbook?.reviewed || {}).reduce((a, b) => a + b, 0)
  info.textContent = meta.excel_error
    ? '当前显示上次索引。' + meta.excel_error
    : meta.workbook
      ? meta.workbook.name + '　已复核 ' + count + ' 条 · 保存文件后再同步'
      : '本机发现 Excel 文件，点击同步后载入。'
  b.onclick = async () => {
    if (b.disabled) return
    b.disabled = true
    info.textContent = '正在核对分区和样本，当前页面仍可浏览…'
    try {
      const res = await fetch('/api/workbook/reload', {
        method: 'POST',
        headers: { 'X-Workbook': 'reload' },
      })
      const data = await res.json()
      if (!res.ok) throw Error(data.error || '同步失败。')
      await refresh()
      info.textContent =
        '已同步 ' +
        data.rows.toLocaleString('en-US') +
        ' 条 · 已复核 ' +
        Object.values(data.reviewed).reduce((a, b) => a + b, 0) +
        ' 条'
    } catch (e) {
      info.textContent = '保留上次索引。' + e.message
    } finally {
      b.disabled = false
    }
  }
}

// Excel interprets leading formula markers even when pasting plain clipboard text.
export function pasteField(value) {
  const s = String(value ?? '').replace(/[\t\r\n]+/g, ' ')
  return /^\s*[=+\-@＝＋－＠]/u.test(s) ? "'" + s : s
}
