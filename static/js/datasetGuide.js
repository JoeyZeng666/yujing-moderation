import { esc, dialog } from './ui.js'

const reference = {
  sccd2: [
    'SCCD · 微博原帖与评论',
    'https://github.com/STAIR-BUPT/SCCD',
    '只判断评论是否针对个人发起攻击，排除之前已测过的整组原帖。',
  ],
  media: [
    'BullyDataset · 微博评论',
    'https://github.com/NijiaLu/BullyDataset',
    '正式测试只采用三人一致的标注。留出二比一的分歧样本。',
  ],
  bank2: [
    'FBS · 伪基站短信',
    'https://github.com/Cypher-Z/FBS_SMS_Dataset',
    '欺诈类只有正例，只能观察召回。公共议题仅测话题识别。',
  ],
  chifraud: [
    'ChiFraud · 2023 网页',
    'https://github.com/xuemingxxx/ChiFraud',
    '用普通网页和有偿招揽网页作同来源对照。与私聊的文体不同。',
  ],
  policy2: [
    'PiLab · 调休讨论',
    'https://github.com/PiLab-ZJU/Datasets-PolicyPublicOpinion',
    '仅有话题标签。普通政治讨论不自动构成风险。',
  ],
  safe: [
    'ChineseSafe · 公开测试分区',
    'https://huggingface.co/datasets/SUSTech/ChineseSafe',
    '混合来源，保留该基准标签。仅用于专项研究，不能当成已验证的真实聊天。',
  ],
  nus: [
    'NUS · 中文短信',
    'https://www.kaggle.com/datasets/rtatman/the-national-university-of-singapore-sms-corpus',
    '志愿者提供，未标注风险。不能直接当作正常负例。',
  ],
  cold_train: [
    'COLD · 公开评论',
    'https://github.com/thu-coai/COLDataset',
    '原始任务是冒犯语言检测。训练只取官方 train，验证仅取 dev 文件内明确标为 dev 的记录。',
  ],
  toxicn: [
    'ToxiCN · 知乎与贴吧',
    'https://www.kaggle.com/datasets/ljy201788027/chinese-toxic-language-dataset',
    '仅取训练分区。转述另列，不能把引用攻击言论的人当作攻击者。上游仓库限制非商业和衍生作品分发。',
  ],
  swsr: [
    'SWSR · 微博互动',
    'https://github.com/aggiejiang/SWSR',
    '微博与评论按原帖分组。标签描述性别歧视，性冒犯不能直接当作色情。',
  ],
  tele: [
    'TeleAntiFraud · 应用研究',
    'https://arxiv.org/abs/2503.24115',
    '源数据含真实语音转写、扩写和模拟。只保留适合输入长度的完整对话及通话级标签。',
  ],
  telegram: [
    'Telegram · Kaggle',
    'https://www.kaggle.com/datasets/bk9xmsedrt/telegram-message-safety-classification-dataset',
    '无法独立确认标签质量。保留发布者分类，移除打分和解释，不作为正式答案。',
  ],
}
const aliases = {
  extra: 'media',
  sccd: 'sccd2',
  fbs: 'bank2',
  money2: 'bank2',
  other2: 'bank2',
  public2: 'bank2',
  pilab: 'policy2',
  cold_dev: 'cold_train',
  cold: 'cold_train',
}
const sourceName = (k) => aliases[k] || k
const newSplits = ['holdout', 'nextdev', 'nexttrain', 'review', 'special', 'slang', 'unlabeled']
export const isNew = (k) => newSplits.includes(k)
function link(k) {
  const ref = reference[sourceName(k)]
  return ref
    ? '<a href="' +
        ref[1] +
        '" class="link" rel="noopener noreferrer" target="_blank">' +
        esc(ref[0]) +
        ' ↗</a>'
    : ''
}
export function sourceLink(k) {
  const a = link(k)
  return a ? '　' + a : ''
}
export function guide(meta, key) {
  const sources = new Set(meta.sets[key].map(sourceName))
  const panels = [...sources]
    .filter((k) => reference[k])
    .map((k) => '<p>' + link(k) + '<br>' + esc(reference[k][2]) + '</p>')
    .join('')
  const stage = isNew(key)
    ? '<p>新测试先冻结，训练和验证候选随后建立。没有调用模型评分。来源行号从 1 开始，不计表头。为方便核对，公开版本保留记录指纹和来源，不打包第三方原文。</p>'
    : ''
  dialog(
    '数据来源与标注范围',
    stage +
      panels +
      '<p>来源许可各不相同，研究候选仍需核实部署和再分发条件。涉及个人信息的字段已经过规则替换，仍可能有遗漏。请在本机查阅。</p>',
  )
}
export function annotations(r) {
  const note = reference[sourceName(r.set)]?.[2] || ''
  const extra = r.extra
  const detail = [
    r.category !== '综合' ? r.category : '',
    r.task,
    r.label,
    extra.target,
    extra.intent,
    extra.original,
    extra.platform,
    extra.origin,
  ].filter(Boolean)
  const chips = r.patterns.map((x) => '<span>' + esc(x) + '</span>').join('')
  return (
    '<p class="source-tags">' +
    detail.map(esc).join(' · ') +
    '</p><small>' +
    esc(note) +
    '</small>' +
    (chips
      ? '<div class="cue-tags">' + chips + '</div><small>写法线索仅帮助抽查，不代表有风险。</small>'
      : '') +
    '<details class="fingerprint"><summary>核对样本指纹</summary><code>' +
    esc(r.text_sha256) +
    '</code></details>'
  )
}
