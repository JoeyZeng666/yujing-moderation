# 数据与模型来源

[32 个候选上游文件](../上游文件.csv)列出完整来源地址和 SHA-256。文件名是原始采集标识。入选情况见[数据说明](../../README.md)和清单的“来源”“用途”两列。历史候选文件不一定参与训练。

| 上游项目 | 本次使用范围 |
| --- | --- |
| [SCCD 原始库](https://github.com/STAIR-BUPT/SCCD)及[论文](https://aclanthology.org/2025.coling-main.639/) | 按原帖分组的微博互动 |
| [BullyDataset](https://github.com/NijiaLu/BullyDataset) | 三人标注的微博欺凌数据 |
| [FBS SMS Dataset](https://github.com/Cypher-Z/FBS_SMS_Dataset) | 伪基站短信。引用 Yiming Zhang 等，2020，[Lies in the Air: Characterizing Fake-base-station Spam Ecosystem in China](https://doi.org/10.1145/3372297.3417257)，ACM CCS 2020 |
| [ChiFraud](https://github.com/xuemingxxx/ChiFraud) | 2023 网页任务的普通与招揽类 |
| [PiLab 政策舆情](https://github.com/PiLab-ZJU/Datasets-PolicyPublicOpinion) | 调休讨论，限话题 |
| [ChineseSafe](https://huggingface.co/datasets/SUSTech/ChineseSafe) | 公开测试分区的专项样本 |
| [COLD](https://github.com/thu-coai/COLDataset) | 本轮单项监督 4,744 条，验证 720 条 |
| [SWSR 原库](https://github.com/aggiejiang/SWSR)与[Kaggle 镜像](https://www.kaggle.com/datasets/charliegong/sexism-hate-speech-chinese) | 评论文件核对一致，按微博原帖分组。训练 1,383 组互动，验证 239 组互动 |
| [TeleAntiFraud 论文](https://arxiv.org/abs/2503.24115)与[Kaggle 文件](https://www.kaggle.com/datasets/divyanshsharma23/research28k) | 含真实转写及合成来源。因格式偏差，仅用于探索和诊断，正式权重未使用 |
| [ChineseHarm-bench](https://huggingface.co/datasets/zjunlp/ChineseHarm-bench) | 本次单独报告的历史诊断。两项测试使用相同的 875 条正常对照 |

原始来源的许可分别保留在 [COLD](COLD_LICENSE)、[SWSR](SWSR_LICENSE) 和 [PiLab](license-policy)。公开可访问与允许再分发、商用是不同的授权问题。此目录作为本地实验记录保存。部分对话可能含有冒犯、诈骗或成人话题。

## 模型与推理

- [Kev 实现](https://github.com/jaredpalmer/kev/tree/3293aa87b21a121ea36939f684e740e9d1de9cc6) 的模型代码在 [script/kev/vendor/model.py](../../../script/kev/vendor/model.py)，附带 [Apache 2.0 许可证](../../../script/kev/vendor/LICENSE)。本地训练采样、分批、选模与展示代码独立存放。
- 原始 Kev 和 Qwen 的来源、版本、权重布局及校验方法见 [模型说明](../../../models/README.md)。训练结果是本项目自行继续训练的实验版本。
- [腾讯云文本内容安全](https://cloud.tencent.com/document/api/1124/51860) 仅用于历史对比。当前项目不需要云端密钥、SDK 或访问配额。

## 补充材料

[黑话整理](https://wiki.y1ng.org/0x7_%E9%BB%91%E7%81%B0%E4%BA%A7%E7%A0%94%E7%A9%B6/7x7_%E9%BB%91%E8%AF%8D_%E9%BB%91%E8%AF%9D%E5%A4%A7%E5%85%A8/) 用于辅助检索。[safety-dataset](https://github.com/ham-zhao/safety-dataset/tree/cbb4af7f90e303b6d8c4c8deeee46326bda8fb61) 仅用于核对重复。公开词表、Telegram 弱标注、NUS 短信和 ToxiCN 镜像未用于本轮监督训练。
