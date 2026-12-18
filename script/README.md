# 训练、核对与评估

所有命令默认从仓库根目录运行，推荐 Python 3.12。浏览网页只需标准库，验证采样、分组和复算指标只需安装 NumPy。下载和推理步骤见 [models](../models/README.md)。

| 命令 | 作用 |
| --- | --- |
| `python script/train.py --check` | 校验训练问题、标签和权重摘要。复算验证阈值与选模分，无需真实训练 |
| `python script/verify.py` | 检查跨分区重复、文本摘要与可见对话的解析 |
| `python script/evaluate.py` | 从清单、归档分数和历史云端判断重建统计、逐条判断、训练曲线和分页索引 |
| `python script/fetch_models.py --check` | 校验已下载的模型文件 |

运行 `evaluate.py` 前先关闭占用输出文件的应用，计算后重启网页。公开版默认读取[公开清单](../data/README.md)。将授权工作簿置于 `data/审核数据集.xlsx` 后，脚本优先校验并使用它。若运行评估，重新生成的本地索引会包含原文，请勿提交或外传。

## 完整实验

具备原实验工作簿后，先安装 `script/requirements.txt`，下载模型。训练需要支持 BF16 的 CUDA 设备。按以下方式分别运行。

- `python script/verify.py --inference 5` 按编号哈希排序，从测试的每种用途抽取 5 条，按原批次重放两个版本的推理。传入 0 表示全部。不同的计算设备可能产生浮点差异。
- `python script/train.py --output data/experiments/new-run` 显式启动 4 轮训练，结果写入新目录，不改写发布权重。没有完整语料时会提前停止，避免把缺失的正文当作训练输入。

[训练入口](train.py)负责按标注生成问题。[模型与分批](kev/network.py)、[训练循环](kev/fitting.py)及[验证规则](kev/validation.py)分别处理模型加载、参数更新、阈值和轮次选择。网页与离线统计共用[判断规则](kev/metrics.py)。复现记录见[训练说明](../data/training/训练说明.md)及[全量复核](../data/results/全量复核.txt)。

回归测试请在 `script` 目录执行 `python -B -m unittest discover -s tests -v`。
