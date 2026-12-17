# 本机 HTTP 接口

使用 `python -m yujing demo --open` 启动实时服务，默认地址为 `http://127.0.0.1:8766`。报告模式默认 8767，提供数据浏览和本机工作簿同步。浏览器页面与接口同源。只有显式请求腾讯云对比时才提交检测文本到云端。服务不执行屏蔽、封号或通知。

## 单模型接口

按[单模型快速开始](../models/README.md)启动服务。默认回环地址为 `http://127.0.0.1:8768/predict`，只接受 POST JSON，请求中只有 `text` 字段。只运行已选 MacBERT，返回下方双模型接口中的一份判定，顶层有 `overall_level`、`categories`、`context_uncertain`、`model` 等字段。浏览器跨域请求被拒绝。这个接口没有云端分支。服务用于本地演示及压测，未提供生产所需的用户认证和流量控制。

## 对话检测

`POST /api/judge` 只接受 UTF-8 编码的 `application/json`，字段为 `text`。可以输入单句。多轮时每行使用「发言人：内容」。最多 14 条、8 位发言者、360 个字符，计入名称和冒号。不要传入身份资料、平台原始 ID 或预期答案。

```json
{
  "text": "甲：晚上要打语音吗？\n乙：我不想聊了，请别再打了。\n甲：那我换个号打。"
}
```

返回两份判断 `before` 和 `after`，对应原始 Kev 和验证集选出的本机模型。若没有本轮模型安装包，实时演示会使用旧版 Kev，并在界面提示。两次均读取完整对话，判断当前发言。下表说明返回结构，具体分数由模型计算。

| 字段 | 意义 |
| --- | --- |
| `model` | 当前训练后模型名称 |
| `before.model` 和 `after.model` | 本轮两次判断各自的模型名 |
| `after.raw_threshold` | 本轮在验证集上确定的原始风险分阈值 |
| `after.categories.骚扰.raw_risk_score` | 调整阈值前的风险分 |
| `before_ms`、`after_ms`、`total_ms` | 两阶段和合计耗时，单位毫秒，不含首次加载与排队 |
| `after.speaker`、`after.target_turn`、`after.turn_count` | 当前发言人、从 1 开始的发言序号、总轮数 |
| `after.overall_level` | P0 紧急、P1 明确、P2 疑似、NONE 未见风险、UNKNOWN 信息不足 |
| `after.categories` | 涉政、色情、骚扰、诈骗四个对象。允许同时命中多个类别 |
| `after.categories.骚扰.related`、`topic_score` | 是否涉及该话题及相关分 |
| `after.categories.骚扰.level`、`risk_score` | 该类级别或 null，以及具体行为风险分 |
| `after.categories.骚扰.outcome_scores` | 无关 NONE、仅相关 RELATED、P2、P1、P0 五项分数 |
| `after.context_uncertain`、`uncertainty_score` | 上下文是否存疑及对应得分 |

本轮通过等比例调整 P2、P1、P0 的权重，把原阈值映射到展示分 0.5。原始风险分为 r、阈值为 t 时，展示分为 `r × (1 − t) / (r × (1 − t) + (1 − r) × t)`。这一步保留各等级的相对顺序。展示分不能理解为真实违规概率。历史模型未提供原始阈值字段。

`before` 具有相同字段。风险分是三个风险等级之和，达到 0.5 后取其中得分最高的等级。话题相关分为 1 减去无关项。总级别取命中类别中最紧急的一项。无类别达到阈值且存疑分达到 0.5 时返回 UNKNOWN。各项分数未经目标平台校准，不能解读为真实违规概率。

服务在同一把锁下依次计算两份判断。没有模型选择参数。首次提交时初始化模型。错误返回 `{"error":"…"}`，常见状态包括 400 输入格式错误、413 长度超限、415 内容类型错误、429 服务繁忙和 503 只读报告禁用推理。

## 腾讯云文本审核

实时模式提供独立的 `POST /api/tencent` 接口。前端点击「发送到腾讯云对比」后，用同一段文本分别请求本机和腾讯云。若当前文本已经有本机结果，页面直接复用。按 Ctrl+Enter 仅请求本机。云端失败会显示错误，保留本机结果，编辑输入后清除旧的比较。

批量对比使用已保存的 [9,023 次评测结果](benchmark-v2.md)。离线报告以当次返回为准，后续云策略变化可能影响复测。

### 本机配置

在服务端安装 `requirements/tencent.txt` 中的 SDK。使用以下任一配置方法，重启服务生效。

1. 设置环境变量 `TENCENTCLOUD_SECRET_ID` 与 `TENCENTCLOUD_SECRET_KEY`。临时身份另设 `TENCENTCLOUD_SESSION_TOKEN`。如果只设置一半，程序会报错。
2. 在项目外保存只有一组凭据的 UTF-8 CSV，表头为 `SecretId,SecretKey`，可选 `Token`。设置 `YUJING_TENCENT_CSV` 或在项目根目录的 `local.toml` 中填写以下区块。不要把密钥值写进这个文件。

```toml
[tencent]
credentials_file = "../secrets/tencent.csv"
region = "ap-guangzhou"
biz_type = ""
```

环境变量优先。地域和业务策略可分别用 `TENCENTCLOUD_REGION`、`YUJING_TENCENT_BIZTYPE` 覆盖。策略为空时不传 BizType。服务使用 SDK 签名，无需浏览器登录。用 `python -m yujing doctor` 检查配置是否存在，无网络请求。显式运行 `python -m yujing tencent` 会提交一条固定的散步邀请，可能计费。

### 请求与结果

与本机接口沿用相同的字符、轮次和格式限制。只接受以下两个字段，`confirm` 必须是布尔真值。

```json
{"text":"周末下午一起去公园散步吗？","confirm":true}
```

服务端校验输入，将去掉首尾空白的整段原文编码为 UTF-8 和 Base64，传给 [TextModeration](https://cloud.tencent.com/document/api/1124/51860)。包括文本里写的昵称，不附加样本编号、参考标签和账号资料。下面展示一次联调返回的主要字段，省略编号与明细。

```json
{
  "provider": "Tencent Cloud TMS",
  "region": "ap-guangzhou",
  "suggestion": "Review",
  "label": "Abuse",
  "sub_label": "PersonalAttack",
  "score": 82
}
```

| 返回字段 | 解释 |
| --- | --- |
| `suggestion` | Pass 通过、Review 建议复核、Block 建议拦截。服务只展示建议 |
| `label`、`sub_label`、`score` | 云端类别、子标签及其原始置信分。保留空值与零分的区别 |
| `details` | 子结果的标签、建议和分数。过滤原始关键词等字段 |
| `region`、`biz_type`、`request_id` | 请求地域、返回的策略和请求编号，供本机排查 |
| `elapsed_ms` | SDK 调用经过时间，含网络往返。与本机模型计算耗时口径不同 |

原始分不能换算成本地 P 级或违规概率。腾讯云判断整段输入，引用、反诈提醒、群聊或拒绝后的互动尤其需要核对发言人。网页合并显示时将云端结果放入 `tencent` 字段，两个 HTTP 接口仍然独立。

云端同时只处理一个本机请求，遇到超时或失败不自动重发。400 表示缺少明确确认或输入不合法，429 表示正在处理另一条，502 表示上游失败或响应不完整，503 表示当前服务未配置此功能。错误不会被解释成通过。请先看 [隐私说明](../SECURITY.md)。

## 分级对比

- `GET /api/grades` 返回原始计数、三档对照、可选的 P2 排除结果以及本机盲评是否可用。历史二元评测继续由 `/api/competition` 提供。仅统计已经记录的建议，不会调用腾讯云。
- `GET /api/grades/cases?scope=dialogs&system=after&level=P0&kind=extra&page=1` 展示错判为 P0 的消息。按 `page` 分页，每页最多 10 条。`scope` 可选 `dialogs`、`variants`、`pilot`、`mine`。`system` 可选 `after` 或 `tencent`。`level` 可选 `P0`、`P1`、`OTHER`。`kind` 支持 `all`、`expected`、`predicted`、`correct`、`extra`、`missed`、`cell`、`unknown`。查询 `cell` 时用 `column` 指定判定档位。`variant=omit` 只排除参考答案为 P2 的消息。
- `GET /api/grades/blind?page=1` 只提供固定微博样本的抽样序号和脱敏文字，无参考等级和模型输出。需要本机已还原第三方正文。
- `GET /api/grades/mine` 和 `scope=mine` 的样本查询使用 `votes` 参数。按序号用 300 个字符表示个人判断，`0`、`1`、`2` 代表对应 P 级，`n` 表示无风险，`u` 表示信息不足，`-` 表示未标注。只在当前浏览器标签页中保留这些代码，服务端不保存请求或标注。个人判断不进入导出的 `/grades.csv`。
- [口径、分母和已知局限](grades.md)

## 浏览数据

| GET 路径 | 返回内容 |
| --- | --- |
| `/api/status` | 服务类型、设备、是否已载入权重。`ready` 表示服务可用，`tencent` 只检查本机配置与 SDK 是否存在 |
| `/api/catalog/meta` | 各分区条数、来源和可选字段 |
| `/api/catalog?split=holdout&page=1` | 第一页。返回 `page`、`pages`、`size`、`total`、`rows`，每页 20 条 |
| `/api/catalog?split=holdout&review=pending` | 按复核状态筛选，`done` 表示已复核，也支持具体复核意见 |
| `/api/catalog?split=nextdev&part=tele` | 按来源查看通话验证候选 |
| `/api/catalog?split=real&part=sccd&result=fn` | 在旧验收结果里找微博漏判 |
| `/api/draw?pool=all&round=1` | 抽查 10 条。下一组用 `round=2`，只看微博互动用 `pool=conversation` |
| `/api/examples`、`/api/examples?seq=0` | 180 条合成测试的轻量索引和单条完整回放 |

分区 `nexttrain`、`nextdev`、`holdout` 分别是新训练候选、验证候选和冻结主测试。`train`、`dev`、`test`、`real` 是历史分区。另有 `slang`、`special`、`unlabeled`、`review`、`augmentation`、`diagnostic`、`variants`。新版的 `truth` 只针对 `task` 指定的来源任务，不能当作全类别违规真值。抽查页默认折叠标注，接口本身含标注，用于本机质检。

`POST /api/workbook/reload` 使用请求头 `X-Workbook: reload` 和空请求体。只重读本机已配置的工作簿，拒绝从浏览器传入文件和路径。返回总行数、各分区复核数、文件名和指纹。校验失败返回 422，并保留上次索引。业务工作表对应 `custom_train`、`custom_dev`、`custom_test`。

## 本轮冻结对比

- `GET /api/competition` 提供独立测试与分组结果、选模信息、阈值和云端计数。可在 `/competition.csv` 下载汇总。两处均使用本地结果，不会消耗云端次数。
- `GET /api/catalog?split=holdout&scope=primary&compare=local_fp&page=1` 返回主测试里本机的误报。将 `compare` 换成 `local_fn`、`cloud_fp`、`cloud_fn`、`local_win`、`cloud_win`、`both_error` 或 `differ` 可查看其他分歧。训练数据可用 `compare=train` 或 `compare=excluded`。所有情况每页至多 20 条。
- `v2` 是本轮用途或逐条结果。网页样本还带有 `uniform`，表示相同来源重新统一脱敏后的对照。`truth` 为本轮二元标注，空值表示没有可比较的风险结论。历史 `enhanced` 和 `result` 筛选只属于早期实验。
