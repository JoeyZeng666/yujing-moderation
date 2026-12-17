# 开发与复核

在仓库根目录工作，建议 Python 3.12。浏览器使用原生 ES 模块，开发网页无需构建。前端的开发依赖仅用于测试、样式检查和文件版报告。

## 无模型复核

```bash
python -m yujing doctor
python -m yujing audit
python -m unittest discover -s tests -v
```

`doctor` 核对公开索引、选模锁和已安装的权重。`audit` 按逐条记录复算成绩，核对分区、三份 CSV 和 HTTP 压测数据。单元测试使用临时端口和替身，无需真实账户。复核能验证记录之间的一致性，无法证明基础模型预训练没见过公开文本。

## 本地开发

```bash
python -m pip install -r requirements/dev.txt -r requirements.txt -r requirements/tencent.txt
python -m ruff check yujing tests
python -m ruff format --check yujing tests
python -m yujing report --port 8767
```

另开终端。前端建议 Node.js 24 和 `package.json` 固定的 pnpm。Windows 默认使用 Edge。其他平台可运行 `pnpm exec playwright install chromium`。

```bash
pnpm install --frozen-lockfile
pnpm lint
pnpm check
pnpm test:report
```

`pnpm test:report` 默认访问 8767，仅发 GET 请求，检查分页、抽样、标签、意见复制、逐条回放和窄屏布局。用 `LOCAL_URL` 覆盖本机地址。`pnpm test:cloud-ui` 在 8766 的实时页面验证发送确认、结果清空和失败处理，浏览器拦截全部提交并模拟响应。`pnpm test:live` 另行调用已经运行的 8766 推理服务，会真实执行两阶段判断，仅在明确需要重测时运行。

## 导出与复现

```bash
pnpm charts
pnpm bundle
python -m yujing.reporting.offline
```

图表导出需要 8767 报告服务在线。后两步生成 `results/评测报告.html` 及相邻的 `数据页/`，分片读取，不含第三方原文。离线模式不提供实时推理、服务器筛选和抽样。对离线版做浏览器测试时将 `OFFLINE` 环境变量设为 `1` 再执行 `pnpm test:report`。

需要核对原文时执行 `python -m yujing restore-data`。有完整缓存时使用 `--cached-only`。不将原始下载文件、服务器密钥、私有索引或反馈意见加入版本控制。

## 修改实验

- 新数据要有唯一 ID、来源版本、原标签含义、正文指纹与会话分组。先冻结测试，再选验证和训练。相同原帖、同一通话及其改写留在同一分区。
- 真正的旧评测输入与分数应当保持可追溯。不要覆盖现有锁文件或从已知测试结果反推阈值。需要更正时保留原始版本，新增带说明的新版本。
- 最新一轮运行入口在 `yujing/benchmark`，见[本轮训练与验收](docs/benchmark-v2.md)。`python -m yujing audit` 从逐条结果离线复核，勿为复查报告再次批量请求云端。模型包独立于仓库。历史训练阶段见[旧版实验记录](docs/experiments.md)。干净副本保留历史权重和两轮评分记录，历史多阶段实验依赖的中间检查点已清理。当前 `yujing/training/` 仅用于独立的新业务实验，要求四类标签完整且复核通过。它把结果写到新的 `runs/` 子目录，不会替换演示模型。
- 代码依赖 `data/reference.sqlite3` 和配对指纹。公开索引禁止包含第三方原文。工作簿、业务样本和本机配置保持在版本库之外，见[数据说明](docs/data.md)。
- 修改接口或分区时同步更新 Python 测试、浏览器测试和对应文档。拉取请求只提供匿名合成示例及复核步骤。
