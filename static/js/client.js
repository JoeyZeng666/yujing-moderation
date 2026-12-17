import { offline } from './ui.js'
const waiting = new Map()
function accept(name, payload) {
  const w = waiting.get(name)
  if (w) {
    waiting.delete(name)
    w.resolve(payload)
  }
}
function chunk(name) {
  if (!/^[a-z]+-\d+$/.test(name)) return Promise.reject(Error('invalid'))
  if (waiting.has(name)) return waiting.get(name).promise
  let resolve, reject
  const promise = new Promise((r, j) => {
    resolve = r
    reject = j
  })
  waiting.set(name, { resolve, reject, promise })
  const script = document.createElement('script')
  script.onload = script.onerror = () => {
    script.remove()
    if (waiting.has(name)) {
      waiting.delete(name)
      reject(Error('缺少数据分片，请完整解压离线报告。'))
    }
  }
  script.src = './数据页/' + name + '.js'
  document.head.appendChild(script)
  return promise
}
async function get(path, signal) {
  const r = await fetch(path, { signal, cache: 'no-store' })
  if (!r.ok) throw Error('数据暂不可用')
  return r.json()
}
async function caseFor(i) {
  return offline
    ? (await chunk('case-' + (Math.floor(i / 20) + 1)))[i % 20]
    : get('/api/examples?seq=' + i)
}

// The static export uses file URLs. Load and discard a single external chunk per page.
if (offline) window.DataTab = { accept }
export { chunk, get, caseFor }
