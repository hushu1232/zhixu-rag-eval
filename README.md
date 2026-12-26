# 溯文 SuWen · RAG 证据评测

用同一组问题对照混合检索和多步检索，检查每个回答需要的依据是否找齐。工具通过 [溯文知识库](https://github.com/hushu1232/suwen) 的接口创建独立会话，解析 SSE 返回的来源、回答和完成事件，生成逐题对照报告。

[查看合成示例报告](examples/report.synthetic.md) · [查看标注示例](examples/dataset.synthetic.json) · [查看计分代码](evals/evidence.py)

## 为什么要逐条核对依据

假设客户问“超过 7 天才发现质量问题，能否换货，运费谁付？”。完整回答需要找到换货期限的例外规定和运费承担条款。如果检索只返回运费条款，即便重复返回三次，也只命中两处依据中的一处。

| 指标 | 计算方法 |
| --- | --- |
| 依据覆盖率 | 每题命中的必要依据数除以该题的必要依据总数。同一依据允许多个等价片段，命中任一片段计一次。 |
| 完整命中 | 一道题所需的全部依据都出现在最终来源中。资料不足题单独复核。 |
| 端到端耗时 | 从创建会话到收到完成事件的时间，包含模型生成时间。 |
| 运行失败 | 超时、断线或未收到完成事件时单独记录，避免把接口故障计为检索漏检。 |

检索覆盖率和回答正确性分别评估。即使材料齐全，回答也可能引用了错误的条款，仍需对照原文复核。

## 运行离线示例

使用 Python 3.10 或更高版本。在仓库根目录执行以下命令。安装依赖后，示例和测试可以离线运行，无需账号或模型密钥。

```bash
python -m pip install -e ".[dev]"
python -m evals.cli validate --dataset examples/dataset.synthetic.json
python -m evals.cli demo --out reports
python -m pytest
```

打开 `reports/demo-evidence.md` 查看逐题结果。[模拟客户端](evals/fake_client.py) 为四道虚构售后问题提供固定的检索结果与耗时，方便复现部分命中、等价片段和资料不足等场景。示例中的数值仅用于展示评测方法。

## 连接自己的溯文实例

1. 在本地设置 `SUWEN_BASE_URL`、`SUWEN_USERNAME` 和 `SUWEN_PASSWORD`，使用有权读取测试文档的账号。
2. 按示例格式准备 `data/dataset.json`。填写当前文档版本、真实片段编号和必要依据，确认账号能访问对应文档。重新切分文档后需重新核对编号。
3. 保持账号、语料与模型一致，先检查服务状态，再运行两种策略。

可用 `SUWEN_TIMEOUT` 设置请求超时秒数，默认 180 秒。仍支持整组旧版 `ZHIXU_*` 配置。设置任一新版连接参数后，客户端只读取新版连接参数，避免混用不同服务的账号和密码。

```bash
python -m evals.cli doctor
python -m evals.cli validate --dataset data/dataset.json
python -m evals.cli run --dataset data/dataset.json --top-k 5
```

默认关闭重排与查询改写。可用 `--rerank` 和 `--query-expansion` 分别启用。实际运行会新建会话并调用已配置的模型服务。报告写入 `reports/`，包含问题和服务信息，请在分享前检查敏感内容。

## 核验工具

- [迁移标注](scripts/remap_chunks.py) 按文档标题和原文引句重新定位片段，默认仅预览。写回时需要同时提供 `--write` 和 `--doc-snapshot`。
- [核查数字来源](scripts/audit_answers.py) 从回答中提取带单位的数字，标出在引用中没有直接匹配的内容，供人工复核。
- [检查资料不足题](scripts/check_insufficient.py) 对照两种策略的回答，检查是否说明缺少的事实。

这些工具需自行准备本地标注，其中前两项还需 `data/chunks_full.json`，包含片段的 `id`、`title`、`position` 和 `content` 字段。仓库只包含评测工具、测试和合成示例。真实语料、运行日志、账号配置及个人评测记录均保留在本地。
