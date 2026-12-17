# 语境 · Social v2 模型说明

该包包含本项目选定的中文对话分类器及分词文件，适合复查实验和离线推理。模型输出会误报、漏报。使用者应在获得授权的业务数据上重新评估。

- 底座来自 [HFL 中文 MacBERT Base](https://huggingface.co/hfl/chinese-macbert-base/tree/a986e004d2a7f2a1c2f5a3edef4e20604a974ed1)。原作者为 Yiming Cui 等，见 [Revisiting Pre-Trained Models for Chinese Natural Language Processing](https://aclanthology.org/2020.findings-emnlp.58/)。原模型卡标明 Apache-2.0。压缩包内附 LICENSE-APACHE-2.0.txt。
- 本项目移除预训练任务头，加入上下文池化以及相关性、风险、严重程度和信息不足分类头，并监督微调编码器。model.safetensors 是修改后的参数。分词表和配置文件沿用上游版本。
- 训练使用 [COLD](https://github.com/thu-coai/COLDataset/tree/a0c55a945497ab58e94aef491180e1cf88ffb864)（Apache-2.0）、[SWSR](https://github.com/aggiejiang/SWSR/tree/7b320184da8f9dd6d366dfe726c6b3e12ac92f77)（MIT）和项目合成对话。压缩包附两份数据来源的许可文本，不含上游消息正文。训练没有使用腾讯云的预测作为标签。
- release.json 记录阈值、训练轮次和 SHA-256。训练代码、来源索引、成绩和局限见 [语境项目](https://github.com/JoeyZeng666/yujing-moderation)。
