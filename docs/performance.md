# 单模型 HTTP 服务性能

同一个 MacBERT 分类器分别运行在受限 CPU 进程和 RTX 5060 Ti 8 GB 上。**CPU 可以独立运行，GPU 的主要优势在于合并请求后的吞吐。** 模型 [SHA-256 和安装方法](../models/README.md)与准确率报告一致。[查看部署图](../results/部署实测.png)

## 如何估算容量

- **4 核 8 GB**。混合输入下每秒完成 8.6 至 14.1 条。若希望 P95 不超过 500 ms，共享两个物理核心时从 2 并发起测，分布在四个物理核心时从 4 并发起测。更高并发能收到响应，等待会更长。
- **RTX 5060 Ti 8 GB**。32 并发下，短测每秒 453 条。持续跑 30,720 次，用时 71.63 秒，每秒 428.9 条，P95 为 83.6 ms。128 并发都收到响应，但相同输入下吞吐下降到每秒 411 条，P95 升至 332 ms。32 是这次混合输入网格中吞吐最高的测试档位。
- **线上留余量**。举例按持续测得吞吐的 60% 做第一轮压测，CPU 可先模拟每秒 5 至 8 条，GPU 可先模拟约 250 条。60% 是容量规划示例。实际应对目标实例重放脱敏的长度分布和到达间隔，观察高峰积压、P95、P99、超时率和内存。

并发是同时等待回答的请求数，一个客户端收到结果就发下一条。每秒完成数用成功数除以该档实耗秒数。P50 是中位数，P95 表示 95% 请求在该时间内返回。例如每秒约 14 条时，4 个持续请求的客户端可以同时使用服务，单条等待中位数约 277 ms。在线人数还取决于每人发言频率。

## 混合验证输入

96 条验证样本中有 32 条 COLD 评论、32 条 SWSR 原帖与评论、32 条合成对话，中位 57 字，最长 348 字。每档循环相同输入，随机打乱。没有复用预测。结果等级均与保存的选模记录一致。

| 资源 | 并发 | 次数 | 每秒完成 | P50 ms | P95 ms | P99 ms | 失败 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [CPU 共享核心](../results/performance/cpu-compact.json) | 1 | 384 | 8.61 | 72.50 | 292.29 | 348.98 | 0 |
| [CPU 共享核心](../results/performance/cpu-compact.json) | 2 | 384 | 8.62 | 205.03 | 423.28 | 578.81 | 0 |
| [CPU 共享核心](../results/performance/cpu-compact.json) | 4 | 384 | 8.60 | 454.23 | 790.62 | 964.99 | 0 |
| [CPU 共享核心](../results/performance/cpu-compact.json) | 8 | 384 | 8.60 | 887.42 | 1410.34 | 1735.11 | 0 |
| [CPU 独立核心](../results/performance/cpu-spread.json) | 1 | 384 | 13.85 | 47.30 | 175.80 | 203.43 | 0 |
| [CPU 独立核心](../results/performance/cpu-spread.json) | 2 | 384 | 13.63 | 130.92 | 278.25 | 333.38 | 0 |
| [CPU 独立核心](../results/performance/cpu-spread.json) | 4 | 384 | 14.09 | 276.77 | 470.94 | 603.16 | 0 |
| [CPU 独立核心](../results/performance/cpu-spread.json) | 8 | 384 | 13.97 | 555.50 | 834.27 | 1023.06 | 0 |
| [CPU 独立核心](../results/performance/cpu-spread.json) | 16 | 384 | 13.07 | 1197.99 | 1634.40 | 1902.36 | 0 |
| [GPU](../results/performance/gpu.json) | 1 | 1,536 | 89.75 | 11.08 | 11.73 | 12.45 | 0 |
| [GPU](../results/performance/gpu.json) | 2 | 1,536 | 91.61 | 21.73 | 23.72 | 25.95 | 0 |
| [GPU](../results/performance/gpu.json) | 4 | 1,536 | 174.51 | 22.82 | 24.19 | 26.04 | 0 |
| [GPU](../results/performance/gpu.json) | 8 | 1,536 | 314.70 | 25.09 | 27.69 | 29.05 | 0 |
| [GPU](../results/performance/gpu.json) | 16 | 1,536 | 363.26 | 43.88 | 49.61 | 50.98 | 0 |
| [GPU](../results/performance/gpu.json) | 32 | 1,536 | 453.23 | 71.21 | 78.10 | 82.83 | 0 |
| [GPU](../results/performance/gpu.json) | 64 | 1,536 | 415.57 | 153.12 | 169.38 | 171.20 | 0 |
| [GPU](../results/performance/gpu.json) | 128 | 1,536 | 411.41 | 307.00 | 331.90 | 337.54 | 0 |
| [GPU 持续](../results/performance/gpu-sustained.json) | 32 | 30,720 | 428.90 | 74.43 | 83.60 | 86.55 | 0 |

## 较短的合成对话

使用公开仓库附带的 96 条合成验证样本，中位 24.5 字，最长 104 字。样本结构、上下文长度与混合组均有区别，结果不宜直接外推。尤其不能把短句的最高吞吐用作长对话容量。

| 资源 | 并发 | 次数 | 每秒完成 | P50 ms | P95 ms | P99 ms | 失败 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [CPU 独立核心](../results/performance/cpu-short.json) | 1 | 288 | 27.34 | 31.90 | 55.76 | 68.49 | 0 |
| [CPU 独立核心](../results/performance/cpu-short.json) | 2 | 288 | 28.04 | 70.04 | 101.78 | 115.94 | 0 |
| [CPU 独立核心](../results/performance/cpu-short.json) | 4 | 288 | 27.79 | 140.76 | 191.36 | 212.43 | 0 |
| [CPU 独立核心](../results/performance/cpu-short.json) | 8 | 288 | 27.64 | 282.98 | 349.90 | 377.63 | 0 |
| [GPU](../results/performance/gpu-short.json) | 1 | 1,536 | 90.49 | 11.04 | 11.56 | 12.35 | 0 |
| [GPU](../results/performance/gpu-short.json) | 8 | 1,536 | 331.24 | 23.99 | 25.52 | 26.20 | 0 |
| [GPU](../results/performance/gpu-short.json) | 32 | 1,536 | 873.79 | 36.53 | 40.97 | 42.06 | 0 |
| [GPU](../results/performance/gpu-short.json) | 64 | 1,536 | 1183.45 | 53.36 | 58.65 | 68.35 | 0 |

**精度检查。** 96 条中有 1 条 `dev-0433` 在冻结记录中为 P2，单条 FP32 和部分混合精度批次给出 P1。存档里该条一项风险分为 0.49991，接近判定界线。原始记录的 `grade_mismatches` 按请求次数统计，包含同一条的反复测量。这里核对的是等级与存档是否相同，不用这些请求计算准确率。

## 条件和边界

- Python 3.12、PyTorch 2.8.0、Transformers 5.17.0。模型为 102,875,157 个 FP32 参数，未做整数化量化。CPU 使用 4 个计算线程，单个推理线程逐条处理。GPU 在 BF16 自动混合精度下将已到达的请求合批，最多 32 条，不额外等待凑批。
- CPU 在 Windows 上设置 4 个逻辑处理器的亲和性和 Job Object 8 GiB 进程提交上限。已核对处理器拓扑。共享组使用同两个物理核心上的 4 条线程，独立组在 4 个不同物理核心上各用 1 条线程。CPU 进程峰值工作集约 1.26 GiB，峰值提交约 2.18 GiB。限制仅作用于推理服务，操作系统和压测客户端另计。没有在阿里云 ECS 上直接测量。
- GPU 测试使用单张 8 GB 显卡，主机未设置上述 CPU 和内存上限。PyTorch 在混合输入测试中最大预留 1,374 MiB，统计不覆盖显卡驱动、CUDA 上下文和其他进程。8 GB 指显存。不同代际的同容量显卡速度会不同。
- 服务端与客户端使用独立进程，回环 HTTP/1.1 复用连接。计时从发请求开始，到读完响应并解析 JSON 为止，包含服务端等待、分词、推理和序列化。每档正式请求前，各客户端先预热一次。CPU 初始化及首条推理约 5.6 至 5.7 秒，GPU 约 6.8 至 6.9 秒，未计入表中。报告不含公网、鉴权、存储、云端调用或网页双模型比较耗时。
- 这是客户端收到响应再继续发送的测试。最高并发表示已验证到该档位，无法由此断定系统硬上限。输入持续以固定速率到达、流量突然升高、文本接近 360 字限制时，等待分布可能变化。持续压测约 72 秒，未测试长时间运行下的资源变化。

## 如何复测

[安装模型](../models/README.md)和对应设备的 Python 依赖后，运行以下命令。工具会自动启停独立的本地单模型服务，使用临时端口，不需打开演示网页。测量结果写入忽略目录 `runs/`。

```bash
python -m yujing.benchmark.load_test --device cpu --clients 1 2 4 8 --repeats 3 --output runs/cpu-short.json
python -m yujing.benchmark.load_test --device cuda --clients 1 8 32 64 --repeats 16 --output runs/gpu-short.json
```

以上默认读取合成验证样本，直接使用可用 CPU，适合在目标实例上跑。混合输入需先按[数据说明](data.md)恢复上游样本。以下是本轮使用的参数。`--placement spread` 在可用逻辑 CPU 中隔一个取一个，`compact` 取连续编号。用前应确认实际拓扑。`--memory-gib` 仅适用于 64 位 Windows。在已经限制资源的 Linux 实例上省略这两个选项。

```bash
python -m yujing.benchmark.load_test --device cpu --placement spread --memory-gib 8 --workload mixed --clients 1 2 4 8 16 --repeats 4 --output runs/cpu-spread.json
python -m yujing.benchmark.load_test --device cpu --placement compact --memory-gib 8 --workload mixed --clients 1 2 4 8 --repeats 4 --output runs/cpu-compact.json
python -m yujing.benchmark.load_test --device cuda --workload mixed --clients 1 2 4 8 16 32 64 128 --repeats 16 --output runs/gpu.json
python -m yujing.benchmark.load_test --device cuda --workload mixed --clients 32 --repeats 320 --output runs/gpu-sustained.json
```

公开的 CPU 短对话测试也设置了 `--placement spread --memory-gib 8`。使用 `python -m yujing.evaluation.performance` 可以离线复核 53,760 次请求的统计。原始数组每项按顺序为样本编号索引、耗时微秒、返回等级。每档还保留实耗总时间、合批大小分布、内存和失败数。见[服务代码](../yujing/inference/service.py)、[压测代码](../yujing/benchmark/load_test.py)、[汇总表](../results/view/deployment.json)。
