# 训练、验证和测试清单

每行一条样本，UTF-8 CSV 带 BOM。表格软件可以直接打开。GitHub 对大表的预览有限，也可用 `python -m yujing --open` 每页浏览 20 条。

| 清单 | 实际用途 | 条数 |
| --- | --- | ---: |
| [train.csv](train.csv) | `train` 用于梯度更新 | 9,542 |
| [validation.csv](validation.csv) | `threshold` 确定阈值，`rank` 选择模型，`diagnostic` 只观察 | 483 + 990 + 280 |
| [test.csv](test.csv) | `primary` 主对比，`supplement` 补充测试 | 1,898 + 4,922 |

## 怎么抽查

1. 主测试筛选 `用途 = primary`。用原任务正负标签对照三个系统的判断，误报看负例里有多少被提示，漏报看正例里有多少没被找出来。
2. 分级对照筛选 `分区 = test` 并排除 `参考等级 = UNKNOWN`，剩 492 条。另有 `variants` 400 条合成改写。没有参考等级的公开数据不能当成 P0、P1 的标准答案。
3. 按同组编号对照上下文或改写。合成对话各轮以 ` / ` 分开。源表的文件定位为实验时的来源行号，旧批次文件名仅供溯源。完整合成文本保留在 [reference.sqlite3](../reference.sqlite3) 的 `samples.payload.turns`。
4. 第三方消息正文不在仓库里。对照[上游数据说明](../../THIRD_PARTY_NOTICES.md)后，有使用权限时运行 `python -m pip install -r requirements.txt` 和 `python -m yujing restore-data` 恢复经过脱敏的本地浏览索引。上游文件如有变动或需要认证，命令会停止，已有报告仍可读取。

## 读懂列名

- **原任务是否为正例** 只针对该数据源的原问题。比如公共议题正例表示相关，不能直接推出违规。空白表示没有该项可用标注。
- **参考等级** 只填写四类分级样本，取风险最高的等级。`NONE` 代表未标出风险，`UNKNOWN` 代表信息不足。四类中的“仅相关”表示出现了话题。
- **Kev、腾讯云建议、MacBERT** 记录模型输出，不参与训练。训练集的预测列留空。腾讯云的 Block、Review 和 Pass 在分级统计时对应 P0、P1 和其余。模型 P2、NONE、UNKNOWN 归入其余。
- **分区** 对应原始索引的分区。`holdout` 为 2,511 条公开测试，`special` 为 2,046 条 ChineseSafe，`real` 为 1,351 条历史公开验收。`test` 和 `variants` 合计 912 条合成数据。

## 如何复核

[只读基准](../reference.sqlite3)含 35,213 条候选、诊断和历史记录。[本轮结果](../observations.sqlite3)记录其中样本的用途和各系统输出。以上三份 CSV 按编号关联后只保留本轮的训练、验证和测试记录，共 18,115 条。6,013 条未入选的训练候选和 500 条重复编号的网页脱敏对照不另计入三表。微博 300 条 [AI 试标](../triage-pilot.csv)复用主测试编号，也不另计。

运行 `python -m yujing.datasets.manifests` 可从两个公开索引复算这三张表，同时核对分组。带 `--write` 会重建 CSV。仅从只读基准读取，不读取任何用户工作簿。[数据拆分和去重](../../docs/data.md)
