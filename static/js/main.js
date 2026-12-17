import { el, liveEnabled, offline } from './ui.js'
import { openDraw } from './draw.js'
import { mountLive } from './live.js'
import { openCharts } from './charts.js'
import { openCases } from './replay.js'
import { openCatalog } from './catalog.js'
import { openCompetition } from './competition.js'
import { openGrades } from './grades.js'

const pages = {
  live: ['live', () => {}],
  compare: ['compare', openCompetition],
  grades: ['grades', openGrades],
  chart: ['chart', () => openCharts('chart')],
  real: ['chart', () => openCharts('real')],
  cpu: ['chart', () => openCharts('cpu')],
  train: ['data', () => openCatalog('train')],
  validation: ['data', () => openCatalog('validation')],
  test: ['data', () => openCatalog('test')],
  slang: ['data', () => openCatalog('slang')],
  cases: ['cases', openCases],
  sample: ['sample', openDraw],
}
const aliases = { data: 'train', dev: 'validation', tests: 'test', deploy: 'cpu' }

async function route() {
  const hash = location.hash.slice(1)
  const requested = Object.hasOwn(aliases, hash) ? aliases[hash] : hash
  const fallback = liveEnabled ? 'live' : 'compare'
  const current =
    Object.hasOwn(pages, requested) &&
    (requested !== 'live' || liveEnabled) &&
    (requested !== 'sample' || !offline)
      ? requested
      : fallback
  const [article, open] = pages[current]
  for (const item of document.querySelectorAll('main > article')) item.hidden = item.id !== article
  for (const link of document.querySelectorAll('header nav a')) {
    const active =
      link.hash ===
      '#' +
        (current === 'sample' ? 'test' : ['cases', 'real'].includes(current) ? 'chart' : current)
    link.classList.toggle('active', active)
    if (active) link.setAttribute('aria-current', 'page')
    else link.removeAttribute('aria-current')
  }
  window.scrollTo(0, 0)
  try {
    await open()
  } catch {
    const target = {
      compare: 'benchmark',
      grades: 'grade-board',
      chart: 'graphs',
      cases: 'replay',
      data: 'catalog',
    }[article]
    if (target)
      el(target).innerHTML =
        '<div class="card empty">暂时没有可用的评测数据，请检查快照文件是否完整。</div>'
  }
}
if (liveEnabled) mountLive()
else {
  el('nav-live').hidden = true
  document.querySelector('.logo').href = '#compare'
  el('state').innerHTML = '<i></i>' + (offline ? '离线报告' : '只读报告')
  el('state').className = 'health ready'
  el('report-note').hidden = offline
}
window.addEventListener('hashchange', route)
route()
