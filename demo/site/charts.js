import { $, num, pct, icon, esc, mode, state, labels, stages } from './ui.js'

function change(a, b, places = 1) {
  const n = Number(((b - a) * 100).toFixed(places))
  return `<span class="delta ${n > 0 ? 'gain' : n < 0 ? 'loss' : ''}">${n > 0 ? '↑' : n < 0 ? '↓' : '—'} ${Math.abs(n).toFixed(places)} 个百分点</span>`
}
function bars(title, denom, values) {
  return `<div class="barrow">
    <div class="axis">${title}<small>共 ${num(denom)} 条</small></div>
    <div class="bars">${values
      .map(
        (
          n,
          i,
        ) => `<div class="bar ${stages[i]}" aria-label="${labels[stages[i]]} ${title} ${n} 条，${pct(n / denom)}">
      <div class="track"><span style="width:${(100 * n) / denom}%"></span></div>
      <span class="numeric">${n} <small>条</small></span><b>${pct(n / denom)}</b>
    </div>`,
      )
      .join('')}</div>
  </div>`
}
const show = (scope, text, filter = '', truth = '') =>
  `<button class="link cases-link" data-show="${esc(scope)}" data-filter="${esc(filter)}" data-truth="${esc(truth)}">${text}${icon('arrow')}</button>`
function card({ title, kind, tag, score, metric, body, foot }) {
  return `<article class="panel chart">
    <div class="row"><h2><i class="tile">${icon(kind)}</i>${title}</h2><span class="muted-tag">${tag}</span></div>
    <div class="score"><span>${metric}</span><div><strong>${pct(score[1])}</strong>${change(...score)}</div><small>训练前 ${pct(score[0])}</small></div>
    <div class="plots">${body}</div><div class="row chart-foot">${foot}</div>
  </article>`
}

function charts(d) {
  const c = d.chain,
    g = d.graded
  const tp = stages.map((s) => c[s].tp),
    fp = stages.map((s) => c[s].fp)
  const positive = c.after.tp + c.after.fn,
    negative = c.after.fp + c.after.tn
  const context = card({
    title: '真实多轮回复',
    kind: 'chat',
    tag: `SCCD · ${c.n} 条`,
    metric: '平衡准确率',
    score: stages.map((s) => c[s].balanced),
    body:
      bars('攻击检出', positive, tp) +
      bars('正常误报', negative, fp) +
      bars(
        '总体判对',
        c.n,
        stages.map((s) => c[s].tp + c[s].tn),
      ),
    foot: `<small>误报越少越好，其他两项越多越好。</small>${show('真实多轮回复', '查看样本')}`,
  })
  const graded = card({
    title: '合成对话分级',
    kind: 'stack',
    tag: `三档核对 · ${g.n} 条`,
    metric: '分级正确率',
    score: stages.map((s) => g[s].accuracy),
    body: ['P0 判对', 'P1 判对', '其他判对']
      .map((name, i) =>
        bars(
          name,
          g.after.matrix[i].reduce((a, b) => a + b),
          stages.map((s) => g[s].matrix[i][i]),
        ),
      )
      .join(''),
    foot: `<small>其他含 P2 和无风险，排除 ${g.unknown} 条信息不足。</small>${show('合成分级', '查看样本')}`,
  })
  return `<div class="insight">
  <i class="tile">${icon('bulb')}</i><div><b>合成分级更准，真实对话仍有漏报</b>
  <p>在 ${c.n} 条微博回复中，训练后少误报 ${fp[0] - fp[1]} 条，也少识别了 ${tp[0] - tp[1]} 条攻击。${positive} 条攻击中仍有 ${c.after.fn} 条漏报。</p></div>
  ${show('真实多轮回复', '检查漏报', '漏报')}
  </div>
  <div class="legend"><span><i class="before"></i>训练前 · 原始 Kev</span><span><i class="after"></i>训练后 · 第 ${state.report.epoch} 轮</span></div>
  <div class="chartgrid">${context}${graded}</div>`
}

const gradeNames = ['P0', 'P1', '其他']
const sum = (ns) => ns.reduce((a, b) => a + b, 0)
function breakdown(g, k) {
  const rows = [...stages, 'tencent']
    .map((stage) => {
      const m = g[stage].matrix
      const actual = sum(m[k]),
        called = sum(m.map((row) => row[k])),
        tp = m[k][k]
      return `<tr class="${stage}"><th>${labels[stage]}</th><td>${called}</td><td>${tp}</td><td>${called - tp}</td><td>${actual - tp}</td><td>${called ? pct(tp / called) : '—'}</td><td>${actual ? pct(tp / actual) : '—'}</td></tr>`
    })
    .join('')
  return `<div class="scroll"><table><thead><tr><th>参考为 ${gradeNames[k]} 的有 ${sum(g.after.matrix[k])} 条</th><th>判为此档</th><th>判对</th><th>多报</th><th>漏掉</th><th>报出的有多少对</th><th>实际的找到多少</th></tr></thead><tbody>${rows}</tbody></table></div>`
}

function gradeTable(d) {
  return `<article class="panel block" id="grade-block">
    <div class="row"><h2>逐档对比</h2>
      <div class="toggle" role="group" aria-label="对比等级">${gradeNames.map((name, i) => `<button data-band="${i}" aria-pressed="${i === 0}">${name}</button>`).join('')}</div>
    </div>
    <p class="caption">仅比较 ${d.graded.n} 条有明确分级的合成样本。P0 为拦截候选，P1 为人工判断，其他为 P2 和无风险。模型输出的“信息不足”归入其他。</p>
    <div id="grade-table">${breakdown(d.graded, 0)}</div>
    <details><summary>腾讯云如何对应等级</summary><p>复用同一批文本的历史返回，将 Block 对应 P0、Review 对应 P1、Pass 对应其他。这里比较两套输出和项目标注的一致程度。服务策略、输入格式和等级定义有差异，不能据此判断线上谁更好。</p>
    <p>另有 ${d.pilot.n} 条微博试标样本，采用 AI 参考等级，缺少 P0。三档判对数量分别为训练前 ${sum(d.pilot.before.matrix.map((x, i) => x[i]))}、训练后 ${sum(d.pilot.after.matrix.map((x, i) => x[i]))}、腾讯云 ${sum(d.pilot.tencent.matrix.map((x, i) => x[i]))}。这些结果单独参考。</p></details>
    </article>`
}

function more(d) {
  const rows = [
    ['公开评论与网页', '任一风险判对', d.fresh, ''],
    ['公开评论', '任一风险判对', d.comments, '新增评论'],
    ['网页片段', '任一风险判对', d.web, '新增网页'],
    ['诈骗短信', '仅正例 · 识别为诈骗', d.sms, '新增诈骗短信', 'tp'],
    ['历史公开样本', '任一风险判对', d.historical, '历史主测试'],
    ['同话不同语境', '整组均正确', d.pairs, '合成分级', 'pairs'],
    ['变体对照原句', '任一风险判对', d.original, '变体原句'],
    ['缩写、谐音等改写', '任一风险判对', d.variant, '变体改写'],
    ['历史色情诊断', '色情单项判对', d.adult, '历史诊断'],
    ['历史诈骗诊断', '诈骗单项判对', d.fraud, '历史诊断'],
  ]
  function lines([name, kind, v, scope, field]) {
    const counts = stages.map((s) =>
      field === 'pairs' ? v[s] : field === 'tp' ? v[s].tp : v[s].tp + v[s].tn,
    )
    return `<tr><th>${scope ? show(scope, name) : name}</th><td>${kind}</td><td>${num(v.n)}</td>${counts.map((n) => `<td>${num(n)} · ${pct(n / v.n, 2)}</td>`).join('')}<td>${change(...counts.map((n) => n / v.n), 2)}</td></tr>`
  }
  return `<article class="panel block"><h2>更多测试场景</h2>
    <p class="caption">每行独立解读。评论与网页是首行的两个子集，诊断任务共用 875 条正常对照。分母有重叠，请勿相加。</p>
    <div class="scroll"><table class="others"><thead><tr><th>测试集</th><th>比较内容</th><th>样本或组数</th><th>训练前</th><th>训练后</th><th>变化</th></tr></thead><tbody>${rows.map(lines).join('')}</tbody></table></div>
    <details><summary>查看五种改写与四类风险</summary>
    <div class="scroll"><table><thead><tr><th>改写方式</th><th>样本量</th><th>训练前判对</th><th>训练后判对</th></tr></thead><tbody>
    ${Object.entries(d.variants)
      .map(
        ([k, v]) =>
          `<tr><th>${esc(k)}</th><td>${v.n}</td><td>${v.before.tp + v.before.tn}</td><td>${v.after.tp + v.after.tn}</td></tr>`,
      )
      .join('')}</tbody></table></div>
    <div class="scroll"><table><thead><tr><th>合成样本类别</th><th>实际风险</th><th>训练前检出</th><th>训练后检出</th><th>训练后误报</th></tr></thead><tbody>
    ${Object.entries(d.categories)
      .map(
        ([k, v]) =>
          `<tr><th>${esc(k)}</th><td>${v.after.tp + v.after.fn}</td><td>${v.before.tp}</td><td>${v.after.tp}</td><td>${v.after.fp}</td></tr>`,
      )
      .join('')}</tbody></table></div>
    <p>按具体类别统计 P0 至 P2 的检出，一条聊天可涉及多类。</p></details></article>`
}

function curve() {
  const pts = state.report.points
  const x = (i) => 46 + i * 110,
    y = (t) => 149 - 120 * t
  return `<article class="panel block curve"><h2>验证集选模过程</h2>
    <p class="caption">483 条定阈值，另用 990 条选择轮次。选模分是多个指标的加权值。</p>
    <svg viewBox="0 0 532 194" role="img" aria-label="原版到第四轮的验证集综合选模分">
    ${[0, 0.5, 1].map((t) => `<line x1="40" x2="510" y1="${y(t)}" y2="${y(t)}" stroke="#e1e7f1"/><text x="4" y="${y(t) + 5}">${t.toFixed(1)}</text>`).join('')}
    <polyline points="${pts.map((p, i) => x(i) + ',' + y(p.kev_score)).join(' ')}" fill="none" stroke="#4156d6" stroke-width="3" />
    ${pts.map((p, i) => `<circle cx="${x(i)}" cy="${y(p.kev_score)}" r="5" fill="${i ? '#4156d6' : '#8da2be'}"/><text x="${x(i)}" y="${y(p.kev_score) - 13}" text-anchor="middle">${p.kev_score.toFixed(3)}</text><text x="${x(i)}" y="178" text-anchor="middle">${i ? '第 ' + i + ' 轮' : '训练前'}</text>`).join('')}</svg>
    <small>训练共 9,542 条。第 ${state.report.epoch} 轮验证得分最高，测试数据不参与选轮次。</small></article>`
}

function methods(d) {
  const c = d.chain,
    h = d.chain_high
  const ci = (v) => v.map((n) => (n * 100).toFixed(2)).join(' 至 ') + ' 个百分点'
  return `<article class="panel block method"><h2>怎样理解这些结果</h2>
  <p>真实多轮来自 ${c.paired.groups} 个此前未入选的微博原帖。原始标注只有攻击或正常，因此按骚扰单项判断，P0 至 P2 均算检出。将攻击检出率与正常判对率取平均，得到平衡准确率。</p>
  <p>只看骚扰 P0 和 P1，训练前检出 ${h.before.tp} 条，训练后检出 ${h.after.tp} 条。公开样本缺少严重度标注，无法核实具体等级。</p>
  <details><summary>查看区间和判断依据</summary>
    <p>以原帖为单位配对重抽 ${num(c.paired.draws)} 次，训练后相对训练前的平衡准确率差值，95% 区间为 ${ci(c.paired.balanced95)}。</p>
    <p>公开评论与网页共 ${num(d.fresh.n)} 条，训练后改对 ${d.fresh.paired.corrected} 条，改错 ${d.fresh.paired.introduced} 条，正确率差值的 95% 区间为 ${ci(d.fresh.paired.accuracy95)}。</p>
    <p>切换阈值用于检查判断条件带来的影响，不会修改原始分值。不同批次浮点计算可能使临界样本的现场结果略有变化。</p>
  </details></article>`
}

export function renderResults(openCases) {
  const d = mode()
  $('results').innerHTML =
    charts(d) +
    gradeTable(d) +
    more(d) +
    `<div class="chartgrid bottom">${curve()}${methods(d)}</div>`
  $('results').onclick = (event) => {
    const button = event.target.closest('button')
    if (!button) return
    if (button.hasAttribute('data-show')) openCases(button.dataset)
    if (button.hasAttribute('data-band')) {
      for (const b of $('results').querySelectorAll('[data-band]'))
        b.setAttribute('aria-pressed', b === button)
      $('grade-table').innerHTML = breakdown(d.graded, Number(button.dataset.band))
    }
  }
}
