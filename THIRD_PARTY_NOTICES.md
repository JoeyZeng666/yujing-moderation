# 第三方来源说明

项目公开提供代码、合成对话、数据来源索引、派生评测结果和单个训练后模型。第三方语料正文、工作簿和认证信息不随仓库分发。代码、模型和数据分别适用其来源条款，项目没有为第三方材料另设统一许可。

## 模型与代码

- `upstream/kev/model.py` 来自 [jaredpalmer/kev](https://github.com/jaredpalmer/kev/tree/3293aa87b21a121ea36939f684e740e9d1de9cc6)，保留 [Apache-2.0 许可](upstream/LICENSE)。[模型与改动说明](upstream/README.md)。
- [Kev 0.8B](https://huggingface.co/jaredpalmer/kev-0.8b) 和 [Qwen3.5 0.8B Base](https://huggingface.co/Qwen/Qwen3.5-0.8B-Base) 另行下载，原始模型卡随上游权重保存。[版本与指纹](models/sources.json)。

- [中文 MacBERT](https://huggingface.co/hfl/chinese-macbert-base) 是本轮候选的中文编码底座。采用 [固定版本](https://huggingface.co/hfl/chinese-macbert-base/tree/a986e004d2a7f2a1c2f5a3edef4e20604a974ed1)，项目增加四类行为、话题、分级及上下文不足的预测头。见[模型修改说明](models/NOTICE.md)和[原模型的 Apache-2.0 许可文本](upstream/LICENSE)。[下载与指纹](yujing/benchmark/encoder_files.py)。
- 可选的[腾讯云 Python SDK](https://github.com/TencentCloud/tencentcloud-sdk-python) 用于 [TextModeration](https://cloud.tencent.com/document/api/1124/51860)。云端调用适用使用者账号的服务条款和计费策略。

## 数据

[只读基准](data/reference.sqlite3) 的 `upstream` 表保存 32 个固定上游文件的下载地址和 SHA-256。样本编号和来源见 `samples` 及 `origins`，正文指纹见 `frozen`。本地副本仅恢复入选记录的脱敏浏览视图。原始下载缓存在 `.cache/research/`，不要外发。

| 上游项目 | 本项目使用范围 |
| --- | --- |
| [SCCD 原始库](https://github.com/STAIR-BUPT/SCCD)及[论文](https://aclanthology.org/2025.coling-main.639/) | 按原帖分组的微博互动 |
| [BullyDataset](https://github.com/NijiaLu/BullyDataset) | 三人标注的微博欺凌数据 |
| [FBS SMS Dataset](https://github.com/Cypher-Z/FBS_SMS_Dataset) | 伪基站短信。引用 Yiming Zhang 等，2020，[Lies in the Air: Characterizing Fake-base-station Spam Ecosystem in China](https://doi.org/10.1145/3372297.3417257)，ACM CCS 2020 |
| [ChiFraud](https://github.com/xuemingxxx/ChiFraud) | 2023 网页任务的普通与招揽类 |
| [PiLab 政策舆情](https://github.com/PiLab-ZJU/Datasets-PolicyPublicOpinion) | 调休讨论，限话题 |
| [ChineseSafe](https://huggingface.co/datasets/SUSTech/ChineseSafe) | 公开测试分区的专项样本 |
| [NUS SMS Corpus](https://www.kaggle.com/datasets/rtatman/the-national-university-of-singapore-sms-corpus) | 捐赠短信，无风险标签 |
| [COLD](https://github.com/thu-coai/COLDataset)（[Apache-2.0](upstream/COLD_LICENSE)） | 本轮单项监督 4,744 条，验证 720 条。历史诊断使用测试分区 |
| [ToxiCN 原库](https://github.com/DUT-lujunyu/ToxiCN)与[Kaggle 镜像](https://www.kaggle.com/datasets/ljy201788027/chinese-toxic-language-dataset) | 原库标有非商业和禁止演绎条件，镜像的标示不同，本轮不用于训练。转述另存 |
| [SWSR 原库](https://github.com/aggiejiang/SWSR)（[MIT](upstream/SWSR_LICENSE)）与[Kaggle 镜像](https://www.kaggle.com/datasets/charliegong/sexism-hate-speech-chinese) | 评论文件核对一致，按微博原帖分组。训练 1,383 组互动，验证 239 组互动 |
| [TeleAntiFraud 论文](https://arxiv.org/abs/2503.24115)与[Kaggle 文件](https://www.kaggle.com/datasets/divyanshsharma23/research28k) | 含真实转写及合成来源。因格式偏差，仅用于探索和诊断，正式权重未使用 |
| [Telegram 消息](https://www.kaggle.com/datasets/bk9xmsedrt/telegram-message-safety-classification-dataset) | 弱标注复核，写法和语境研究，不计入正式成绩 |
| [ChineseHarm-bench](https://huggingface.co/datasets/zjunlp/ChineseHarm-bench) | 老版压力测试 |
| [Konsheng 词表](https://github.com/Konsheng/Sensitive-lexicon)和[fwwdn 词表](https://github.com/fwwdn/sensitive-stop-words) | 历史关键词基线，仅保留命中统计 |

[黑话整理页](https://wiki.y1ng.org/0x7_%E9%BB%91%E7%81%B0%E4%BA%A7%E7%A0%94%E7%A9%B6/7x7_%E9%BB%91%E8%AF%8D_%E9%BB%91%E8%AF%9D%E5%A4%A7%E5%85%A8/)用于辅助选取检索词。所列微信文章、腾讯云和 DataCon 的二级资料未能全部独立核验，未作为有标签的训练或测试样本。[safety-dataset](https://github.com/ham-zhao/safety-dataset/tree/cbb4af7f90e303b6d8c4c8deeee46326bda8fb61) 仅用于[核对两个文件之间的重复](docs/data.md)。
