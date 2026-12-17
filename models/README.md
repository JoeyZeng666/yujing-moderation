# 只运行最终模型

单模型用 MacBERT，一次输出四类话题和风险等级。依赖建议安装到独立的 Python 3.12 环境。在仓库根目录运行以下命令。

```bash
python -m pip install -r requirements/cpu.txt
python -m yujing model
python -m yujing.inference.service --device cpu --threads 4
```

CUDA 环境改装 `requirements/cuda.txt`，最后一行改用 `python -m yujing.inference.service --device cuda`。该服务只监听回环地址，不调用腾讯云。每个请求传一段完整对话。可另开一个终端运行以下 Python 示例。

```python
import json
from urllib.request import Request, urlopen

payload = {"text": "甲：别再联系我了。\n乙：那我换个号再加你。"}
request = Request(
    "http://127.0.0.1:8768/predict",
    data=json.dumps(payload, ensure_ascii=False).encode(),
    headers={"Content-Type": "application/json"},
)
with urlopen(request, timeout=30) as response:
    result = json.load(response)
print(result["overall_level"], result["categories"]["骚扰"])
```

在已有 Python 程序中可以省去 HTTP，复用一个推理实例。

```python
from yujing.inference.single import LocalEncoder

predict = LocalEncoder(device="cpu", threads=4)
result = predict("甲：别再联系我了。\n乙：那我换个号再加你。")
print(result["overall_level"], result["context_uncertain"])
```

## 获取与核验

- [下载模型包](https://github.com/JoeyZeng666/yujing-moderation/releases/download/v1.0.0/yujing-social-v2.zip)，共 382,173,708 字节。可离线运行 `python -m yujing install yujing-social-v2.zip`，版本、文件清单、参数和分词器均经过校验。
- 包的 SHA-256 为 `0c7850c4b62908ad512563a1d7962d2d4fb95c05da3ab39237014c4c03541afa`。
- FP32 权重有 102,875,157 个参数，共 411,524,740 字节。权重文件 SHA-256 为 `e4a1c8111500711835fe6278bb282761d9359cc38a6893536faf09f306d3a31f`。
- 权重安装在 `models/social-v2/`。压缩包固定在 [GitHub Release](https://github.com/JoeyZeng666/yujing-moderation/releases/tag/v1.0.0)，下载可续传。程序不执行包内代码。
- 运行 `python -m yujing doctor` 核对安装。复核历史评测只需要 `python -m yujing audit`。见[模型修改和来源](NOTICE.md)、[选模记录](../results/view/selection.lock.json)和[性能测试](../docs/performance.md)。

## 在网页里同时看训练前后

运行 `python -m yujing demo --open`，或使用 `python -m yujing demo --device cuda --open`。程序创建虚拟环境，安装依赖，下载已选模型和约 1.84 GB 的原始 Kev 依赖，启动 [网页](http://127.0.0.1:8766/#live)。请给 Python 依赖、模型与缓存预留空间。

`python -m yujing fetch --dry-run` 预估原始模型所需下载量。`python -m yujing fetch` 按 [sources.json](sources.json) 校验并下载。已有环境执行 `python -m yujing serve --device cpu --open`。两次前向推理都在同一服务中运行，速度与单模型服务不同。页面的[腾讯云对比](../docs/api.md#腾讯云文本审核)需要自行配置，只在手动触发时发送文本，可能计费。
