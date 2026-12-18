import { $, api, num, esc, level, grade, state, problem, labels, icon, stages } from './ui.js'
import { fill } from './quick.js'

const filters = ['query', 'source', 'scope', 'truth', 'category', 'result']
const tips = {
  训练集:
    '用于更新参数。公开数据一般只标一个类别，空白类别没有参与监督。这里保留训练标注，不展示训练集预测。',
  验证集: '483 条确定阈值，990 条选择轮次，280 条电话记录单独诊断。可按用途筛选。',
  测试集:
    '包含公开样本、项目合成对照和历史诊断。核对结论按各自的标注范围计算，缺少参考的样本不计分。',
}
let sheet = '测试集',
  page = 1,
  active = 0,
  group = '',
  data = null,
  request = null,
  timer
const hidden = () => $('blind').checked

function options(name, label, counts) {
  $(name).innerHTML =
    `<option value="">${label}</option>` +
    Object.entries(counts)
      .map(([text, n]) => `<option value="${esc(text)}">${esc(text)} · ${num(n)}</option>`)
      .join('')
}
function switchSheet(s) {
  sheet = s
  group = ''
  page = 1
  active = 0
  const meta = state.report.sheets[s]
  for (const b of $('splits').children) b.setAttribute('aria-pressed', b.dataset.sheet === s)
  $('sheet-note').textContent = tips[s]
  options('source', '全部来源', meta.sources)
  options('scope', '全部用途', meta.scopes)
  options('truth', '参考标注', meta.labels)
  for (const id of filters) $(id).value = ''
  $('result').disabled = sheet === '训练集'
}
function choose(i, scroll = false) {
  active = i
  for (const [j, button] of Array.from($('records').children).entries())
    button.setAttribute('aria-pressed', j === i)
  display()
  if (scroll && matchMedia('(max-width: 820px)').matches)
    $('detail').scrollIntoView({ block: 'start' })
}
const resultClass = (v) =>
  v === '正确' ? 'gain' : ['误报', '漏报', '错级'].includes(v) ? 'loss' : ''
function paint() {
  const r = $('records')
  $('total').textContent = `共 ${num(data.total)} 条`
  $('pager').hidden = !data.total
  $('prev').disabled = page <= 1
  $('next').disabled = page >= data.pages
  $('shuffle').disabled = data.pages <= 1
  $('page').value = page
  $('page').max = data.pages
  $('pages').textContent = ` / ${num(data.pages)} 页`
  if (!data.total) {
    r.innerHTML = '<p class="blank">没有符合条件的样本。请调整筛选条件。</p>'
    $('detail').innerHTML = '<p class="blank">暂无样本</p>'
    return
  }
  r.innerHTML = data.rows
    .map((row, i) => {
      const result = row.models?.after.result
      return `<button class="sample" data-idx="${i}"><span class="row">
      <small>${num((page - 1) * data.size + i + 1)} · ${esc(row.source)} · ${esc(row.scope)}</small>
      ${hidden() ? '' : `<span class="label ${resultClass(result)}">${esc(result || row.ref)}</span>`}
      </span><span class="excerpt">${row.chat ? esc(row.chat.replaceAll('\n', '　')) : esc(row.uid) + ' · 仅公开标注'}</span></button>`
    })
    .join('')
  choose(Math.min(active, data.rows.length - 1))
}

function answers(row) {
  const detail = Object.entries(row.labels).filter(([, v]) => v && v !== '无关')
  const marks = detail.map(([k, v]) => esc(k) + ' · ' + esc(v)).join('　')
  return `<div class="ref">
    <div class="row"><b>参考标注</b>${grade(row.ref)}</div>
    ${marks && marks !== row.ref ? `<p>${marks}</p>` : ''}
    ${row.note || row.uncertain ? `<p>${esc(row.note)} ${row.uncertain ? ' · 有不确定性' : ''}</p>` : ''}</div>
    ${
      row.models
        ? `<div class="row rule"><b>模型判断</b><small>核对范围 · ${esc(row.rule)}</small></div>
      ${stages
        .map((s) => {
          const v = row.models[s]
          return `<div class="model-line"><span>${labels[s]}</span><div>${grade(v.grade)} ${Object.entries(
            v.flags,
          )
            .map(([k, l]) => esc(k) + ' ' + esc(l))
            .join(
              '、',
            )}</div><span class="label ${resultClass(v.result)}">${esc(v.result)}</span></div>`
        })
        .join('')}
      ${row.cloud ? `<div class="row cloud"><small>腾讯云历史返回 · ${esc(row.cloud)}（${level(row.cloud)}）</small>${row.pilot ? `<small>AI 试标 · ${esc(level(row.pilot))}</small>` : ''}</div>` : ''}`
        : '<p class="caption">训练记录只展示已有标注。</p>'
    }`
}

function display() {
  const item = data?.rows[active]
  if (!item) return
  const roles = new Map()
  const turns = item.chat
    .split('\n')
    .map((line) => {
      const i = line.indexOf('：')
      const name = i < 0 ? 'A' : line.slice(0, i)
      if (!roles.has(name)) roles.set(name, roles.size)
      return `<div class="turn"><span class="speaker s${roles.get(name) % 3}">${esc(name)}</span><p>${esc(line.slice(i + 1))}</p></div>`
    })
    .join('')
  $('detail').innerHTML =
    `<div class="row detailtitle"><h2>样本详情</h2><button id="send-to-quick" class="link">带入快速测试 ${icon('arrow')}</button></div>
    <span class="meta">${esc(item.uid)} · ${esc(item.source)} · ${esc(item.scope)}</span>
    <div class="conversation">${item.chat ? turns : '<p class="caption">此条来自第三方数据集。公开版保留样本编号、来源、标注和已有判断，不分发聊天原文。</p>'}</div>
    ${hidden() ? '<button id="reveal" class="secondary">查看本条标注和判断</button>' : answers(item)}
    <div class="row family"><small>同组编号　${esc(item.family)}</small><button id="same-group" class="link">查看同组</button></div>`
  $('send-to-quick').hidden = !item.chat
  $('send-to-quick').onclick = () => {
    fill(item.chat)
    location.hash = 'quick'
  }
  $('same-group').onclick = () => {
    switchSheet(sheet)
    group = item.family
    loadCases()
  }
  if ($('reveal')) $('reveal').onclick = () => ($('reveal').outerHTML = answers(item))
}

export async function loadCases(reset = false) {
  clearTimeout(timer)
  request?.abort()
  const controller = new AbortController()
  request = controller
  if (reset) page = 1
  active = 0
  data = null
  $('group-filter').hidden = !group
  if (group) {
    $('group-filter').innerHTML = `同组 · ${esc(group)}　<button class="link">取消</button>`
    $('group-filter').querySelector('button').onclick = () => {
      group = ''
      loadCases(true)
    }
  }
  const params = new URLSearchParams({ sheet, page, size: $('size').value, policy: state.policy })
  for (const field of filters) if ($(field).value) params.set(field, $(field).value)
  if (group) params.set('family', group)
  $('records').setAttribute('aria-busy', 'true')
  $('prev').disabled = $('next').disabled = true
  try {
    const response = await api('cases?' + params, { signal: controller.signal })
    if (controller !== request) return
    data = response
    page = data.page
    problem('')
    paint()
  } catch (e) {
    if (e.name !== 'AbortError') {
      problem(e.message)
      $('records').replaceChildren()
      $('detail').replaceChildren()
      $('total').textContent = '加载失败'
      $('pager').hidden = true
    }
  } finally {
    if (controller === request) $('records').setAttribute('aria-busy', 'false')
  }
}

export function openCases({ show, filter, truth }) {
  switchSheet('测试集')
  $('scope').value = show || ''
  $('result').value = filter || ''
  $('truth').value = truth || ''
  $('blind').checked = false
  location.hash = 'data'
}

export function initCases() {
  for (const [name, info] of Object.entries(state.report.sheets)) {
    const b = document.createElement('button')
    b.innerHTML = `${name} <span>${num(info.count)}</span>`
    b.dataset.sheet = name
    b.onclick = () => {
      switchSheet(name)
      loadCases()
    }
    $('splits').appendChild(b)
  }
  switchSheet(sheet)
  $('records').onclick = (e) => {
    const btn = e.target.closest('[data-idx]')
    if (btn && data) choose(Number(btn.dataset.idx), true)
  }
  $('blind').onchange = () => {
    if (data) paint()
  }
  $('query').oninput = () => {
    clearTimeout(timer)
    timer = setTimeout(() => loadCases(true), 240)
  }
  $('query').onkeydown = (e) => {
    if (e.key === 'Enter') loadCases(true)
  }
  for (const id of [...filters.slice(1), 'size']) $(id).onchange = () => loadCases(true)
  $('reset').onclick = () => {
    switchSheet(sheet)
    loadCases()
  }
  function jump(n) {
    if (!data) return
    page = Math.min(data.pages, Math.max(1, Math.round(n) || page))
    loadCases()
    if ($('total').getBoundingClientRect().top < 90) $('total').scrollIntoView({ block: 'start' })
  }
  $('prev').onclick = () => jump(page - 1)
  $('next').onclick = () => jump(page + 1)
  $('shuffle').onclick = () => {
    if (!data || data.pages < 2) return
    const other = 1 + Math.floor(Math.random() * (data.pages - 1))
    jump(other >= page ? other + 1 : other)
  }
  $('page').onchange = () => jump(Number($('page').value))
  $('page').onkeydown = (e) => {
    if (e.key === 'Enter') $('page').blur()
  }
}
