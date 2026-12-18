# 模型与下载

在项目根目录运行下列命令。下载工具使用 Python 标准库，支持中断后重试，所有文件按字节数与 SHA-256 校验。

```bash
python -m pip install -r script/requirements.txt
python script/fetch_models.py
python script/fetch_models.py --check
python -B demo/server.py --open --warm
```

| 路径 | 内容 |
| --- | --- |
| `models/qwen/` | [Qwen3.5-0.8B-Base](https://huggingface.co/Qwen/Qwen3.5-0.8B-Base/tree/dc7cdfe2ee4154fa7e30f5b51ca41bfa40174e68) 共享底座 |
| `models/kev/` | [原始 Kev 0.8B](https://huggingface.co/jaredpalmer/kev-0.8b/tree/bf75a6a8848ea6960ff2ed108d9ed44c2941174f) 适配器、分词器和决策头 |
| `models/trained/kev-chat.safetensors` | [第 4 轮微调参数](https://github.com/JoeyZeng666/yujing-moderation/releases/download/v2.0.0/kev-chat.safetensors)，45,442,256 字节 |

如果已有权重，可按[固定版本清单](sources.json)和[适配器信息](trained/adapter.json)直接放入对应目录，再用 `--check` 核对。模型用到三组文件。只看图表或复算已归档的指标不需要任何权重。

微调文件的 SHA-256 为 `a5d98c8e13198ac3808f517b333a5b1de0512e4013839243e62f7138a2fac78d`。

上游决策模型实现与 Apache 2.0 许可保存在 [script/kev/vendor](../script/kev/vendor/)。模型、数据及其他依赖的来源见[第三方说明](../data/source/notices/THIRD_PARTY_NOTICES.md)。
