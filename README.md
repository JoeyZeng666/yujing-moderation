# 语境 · 中文社交对话审核

用轻量决策模型和监督微调，判断中文聊天中是否存在**涉政、色情、骚扰、诈骗**风险。模型分别给出话题、风险分和等级。P0 表示拦截候选，P1 建议人工复核，P2 表示轻微或疑似。程序只给判断，不执行处置。

例如，同一句“那我再打给你”，上文是“好啊，等我下班”还是“别再给我打了”，审核结论可能不同。项目用成组对话检验这类语境差异。

**[免安装报告](https://github.com/JoeyZeng666/yujing-moderation/releases/download/v1.0.0/yujing-report.zip)** · [下载模型](https://github.com/JoeyZeng666/yujing-moderation/releases/tag/v1.0.0) · [训练记录](docs/benchmark-v2.md) · [对比图](results/腾讯云对比.png) · [分级图](results/分级对比.png) · [性能实测](docs/performance.md)

## 快速运行

只看结果可下载上方免安装报告，完整解压后打开 `评测报告.html`。运行带搜索和抽查功能的网页只需 Python 3.11 以上的标准库，无需显卡、模型或云密钥。

```bash
git clone https://github.com/JoeyZeng666/yujing-moderation.git
cd yujing-moderation
python -m yujing --open
```

网页提供评测对比、分级、数据集分页浏览和部署实测。`python -m yujing audit` 可离线复算。

要输入自己的对话，用 Python 3.12 运行 `python -m yujing demo --open`。首次会创建独立环境，安装依赖并下载两个模型。仅部署训练后的单个模型，见[单模型快速开始](models/README.md)。

## 数据来自哪里

| 用途 | 数量 | 来源及位置 |
| --- | ---: | --- |
| [训练集](data/splits/train.csv) | 9,542 | [COLD](https://github.com/thu-coai/COLDataset) 4,744 条、[SWSR](https://github.com/aggiejiang/SWSR) 1,383 条，另有 3,415 条合成对话 |
| [验证集](data/splits/validation.csv) | 1,753 | 483 条定阈值、990 条选模型、280 条仅作诊断 |
| [测试集](data/splits/test.csv) | 6,820 | 2,511 条公开测试、2,046 条 [ChineseSafe](https://huggingface.co/datasets/SUSTech/ChineseSafe)、1,351 条历史公开验收、512 条合成对话、400 条改写对照 |

2,511 条公开测试中，[BullyDataset](https://github.com/NijiaLu/BullyDataset) 1,000 条、[SCCD](https://github.com/STAIR-BUPT/SCCD) 398 条、[ChiFraud](https://github.com/xuemingxxx/ChiFraud) 500 条有正负标签，用于主对比。[FBS 短信](https://github.com/Cypher-Z/FBS_SMS_Dataset)的 313 条诈骗正例和 FBS、[PiLab](https://github.com/PiLab-ZJU/Datasets-PolicyPublicOpinion) 的 300 条公共议题另报。

CSV 可用 Excel 打开。合成对话含正文，第三方记录提供来源定位和标签。按会话或原帖分组，测试集不参与本轮权重更新和选模。[数据说明](data/splits/README.md) · [原文恢复与限制](docs/data.md) · [来源及许可](THIRD_PARTY_NOTICES.md)

## 对比结果

**公开主测试，共 1,898 条。** 只比较有没有提示风险。腾讯云计 Review 或 Block，模型计任一 P 级。正例 948 条，负例 950 条。

| 系统 | 判对 | 准确率 | 误报 ↓ | 漏报 ↓ | 找回的风险占比 ↑ |
| --- | ---: | ---: | ---: | ---: | ---: |
| 原始 Kev 0.8B | 1,278 | 67.33% | 593 | **27** | **97.15%** |
| 腾讯云默认策略 | 1,171 | 61.70% | **69** | 658 | 30.59% |
| 微调后 MacBERT | **1,310** | **69.02%** | 96 | 492 | 48.10% |

相对腾讯云，微调后模型少漏 166 条，多误报 27 条。仍有 492 条风险漏报。原始 Kev 和最终模型使用不同底座，差异包含架构、训练和阈值的共同影响。主测试包含网页与微博，不能推算真实私聊的准确率。

**只关注 P0、P1。** 公开主测试缺少统一的等级标注。下表用另一个有明确分级的合成子集，排除 20 条信息不足的样本。每格为**判到该档的数量 / 其中判对的数量**。

| 等级 | 参考数量 | 原始 Kev | 腾讯云 | 微调后 MacBERT |
| --- | ---: | ---: | ---: | ---: |
| P0 · 拦截候选 | 27 | 25 / 15 | 36 / 1 | 39 / 23 |
| P1 · 人工复核 | 195 | 361 / 185 | 19 / 9 | 199 / 160 |
| 其余 · 含 P2 | 270 | 106 / 98 | 437 / 249 | 254 / 229 |
| 三级判对比例 | 492 条 | 60.57% | 52.64% | **83.74%** |

腾讯云按 Block、Review、Pass 对齐三档。另有 295 条微博 AI 试标，腾讯云与试标一致 227 条，微调模型 215 条。该试标没有 P0，尚需人工复核。[分级方法](docs/grades.md) · [逐项指标](results/分级对比.csv)

## 模型大小和速度

**普通 4 核 8 GB 服务器可以试跑单模型，无需 GPU。** 最终模型有 102,875,157 个参数，FP32 权重 392.5 MiB，下载包 364.5 MiB。CPU 测试限制 4 个逻辑 CPU 和 8 GiB 进程提交内存，峰值提交约 2.2 GiB。云实例的实际性能需按机型复测。

| 单模型 HTTP 服务 | 并发请求 | 每秒完成 | 中位耗时 | 95% 请求在此时间内完成 |
| --- | ---: | ---: | ---: | ---: |
| CPU · 共享 2 个物理核心 | 1 | 8.6 | 73 ms | 292 ms |
| 同上 | 2 | 8.6 | 205 ms | 423 ms |
| CPU · 分布在 4 个物理核心 | 1 | 13.9 | 47 ms | 176 ms |
| 同上 | 4 | 14.1 | 277 ms | 471 ms |
| RTX 5060 Ti · 8 GB | 1 | 89.8 | 11 ms | 12 ms |
| 同上，持续 30,720 次 | 32 | **428.9** | 74 ms | 84 ms |

以 95% 的请求在 500 ms 内完成为例，CPU 可从 2 至 4 并发起测，显卡可从 16 至 32 并发起测。使用相同的 96 条混合验证样本循环请求，中位 57 字。包含本地 HTTP、分词、等待和推理，排除冷启动、公网和双模型网页开销。[全部并发档位与复测命令](docs/performance.md) · [逐次耗时](results/performance/)
