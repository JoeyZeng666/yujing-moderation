import { el, offline, liveEnabled, cats, grades, esc, tag, pct } from './ui.js'
import { get, caseFor } from './client.js'
import { loadConversation } from './live.js'
let allCases = null,
  cursor = 0,
  visible = []
function matches(d) {
  const filter = el('slice').value,
    topic = el('topic').value
  if (d.split !== 'challenge') return false
  if (topic && !d.expected.topics.includes(topic)) return false
  if (el('severity').value && d.expected.grade !== el('severity').value) return false
  const pre = d.before.overall_level,
    post = d.after.overall_level,
    truth = d.expected.grade
  return {
    all: true,
    fixed: pre !== truth && post === truth,
    regressed: pre === truth && post !== truth,
    wrong: post !== truth,
    fp: truth === 'NONE' && post.startsWith('P'),
    fn: truth.startsWith('P') && !post.startsWith('P'),
  }[filter]
}
let replaySeq = 0
async function replay() {
  const request = ++replaySeq
  if (!allCases) return
  visible = allCases.filter(matches)
  el('nCases').textContent = visible.length + ' 条'
  if (!visible.length) {
    el('replay').innerHTML = '<div class="card empty">当前条件下没有样本。</div>'
    return
  }
  cursor = (cursor + visible.length) % visible.length
  let d
  el('replay').innerHTML = '<div class="card empty">正在读取样本…</div>'
  try {
    d = await caseFor(visible[cursor].seq)
  } catch {
    if (request === replaySeq)
      el('replay').innerHTML = '<div class="card empty">读取样本失败，请确认数据页目录完整。</div>'
    return
  }
  if (request !== replaySeq) return
  const e = d.expected,
    stageTag = (k, x) =>
      '<div><small>' +
      k +
      '</small>' +
      tag(x) +
      (x.startsWith('P') ? '<small>' + grades[x] + '</small>' : '') +
      '</div>'
  const sibling = allCases.find((a) => a.group === d.group && a.id !== d.id && a.split === d.split)
  const check = (c, o) =>
    '<div class="caselevel">' +
    tag(o.categories[c].level || (o.categories[c].related ? 'RELATED' : null)) +
    '<small>' +
    pct(o.categories[c].risk_score) +
    '</small></div>'
  el('replay').innerHTML = `
 <div class="replayTop"><select id="pick" aria-label="选择样本">${visible.map((r, i) => '<option value="' + i + '" ' + (cursor === i ? 'selected' : '') + '>' + (i + 1) + ' · ' + esc(r.turns.at(-1).slice(0, 38)) + '</option>').join('')}</select>
 <div class="row"><button class="subtle" id="prev">上一条</button><span class="small">${cursor + 1} / ${visible.length}</span><button class="subtle" id="next">下一条</button></div></div>
 <div class="casegrid"><section class="card block"><div class="row"><h2>聊天记录</h2><small>独立盲测 · ${esc(d.id)}</small></div>
 <div>${d.turns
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
   .join('')}</div>
 <div class="tags">${sibling ? '<button id="sibling" class="subtle">查看另一段上文</button>' : ''}${liveEnabled ? '<button class="subtle" id="load">载入检测页</button>' : ''}</div></section>
 <section class="card block"><h2>判断对照</h2><div class="actual">${stageTag('预期标注', e.grade) + stageTag('训练前', d.before.overall_level) + stageTag('训练后', d.after.overall_level)}</div>
 <div class="table"><table><thead><tr><th>类别</th><th>预期</th><th>训练前</th><th>训练后</th></tr></thead><tbody>
 ${cats.map((c) => '<tr><td>' + c + '</td><td>' + tag(e.risks[c] || (e.topics.includes(c) ? 'RELATED' : null)) + '</td><td>' + check(c, d.before) + '</td><td>' + check(c, d.after) + '</td></tr>').join('')}
 </tbody></table></div><p class="small">百分比为该类风险分。“仅相关”表示涉及话题，未判断为风险行为。</p>
 </section></div>`
  el('prev').onclick = () => {
    cursor--
    replay()
  }
  el('next').onclick = () => {
    cursor++
    replay()
  }
  el('pick').onchange = (e) => {
    cursor = Number(e.target.value)
    replay()
  }
  if (sibling)
    el('sibling').onclick = () => {
      el('slice').value = 'all'
      el('topic').value = ''
      el('severity').value = ''
      cursor = allCases.filter(matches).indexOf(sibling)
      replay()
    }

  if (liveEnabled) el('load').onclick = () => loadConversation(d.turns)
}
el('caseFilters').onchange = () => {
  cursor = 0
  replay()
}

export async function openCases() {
  if (!allCases) allCases = offline ? window.SNAPSHOT.examples : await get('/api/examples')
  if (!Array.isArray(allCases)) {
    allCases = null
    throw Error('Missing index')
  }
  cursor = 0
  await replay()
}
