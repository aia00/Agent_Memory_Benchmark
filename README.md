# Agent Memory Benchmark

这套评测用公开长对话检查 **Memy 有没有把当前缺少的必要信息送进 agent 的上下文**。同一条请求可以在不同的可见窗口里重放，检查哪些信息已经在场、哪些由本次交付补齐。

当前版本 **memy-public-long-v2** 收录 13 段 WildChat 公开会话中的 40 个真实追问，每题前有 1–43 轮完整问答，涵盖办公写作、编程、数据分析、学习和日常任务。每题附两份独立标注和可回查的原文出处。[数据集与评分说明](datasets/memy-public-long-v2/README.md) · [逐题浏览文件](datasets/memy-public-long-v2/examples.html) · [评测能力与局限](audit/README.md)

| 档位 | 追问 | 会话 |
| --- | ---: | ---: |
| 快速 `quick` | 10 | 10 |
| 标准 `standard` | 27 | 13 |
| 完整 `full` | 40 | 13 |

## 离线运行

使用 Python 3.9 或更新版本，在仓库根目录运行以下命令。

```sh
cd datasets/memy-public-long-v2
python3 -B bench.py validate
python3 -B bench.py export --tier quick --out /tmp/memy-inputs.jsonl
python3 -B bench.py demo --tier quick --baseline last-pair --out /tmp/memy-receipts.jsonl
python3 -B bench.py score --tier quick --receipts /tmp/memy-receipts.jsonl
```

把 `export` 生成的逐题输入交给被测算法，每题只包含提问时已发生的历史。下载后在浏览器打开 `examples.html`，可以查看每题的前文、判分点和参考答案。

当前评分器可自动核对逐字引文、来源、截至轮次和交付量。必要信息补齐率按缺项轮计算，并接受忠实的等价表达；公开会话的真实宿主窗口未知，整套语义补齐率还需复核。仓库根目录下运行 `python3 -B audit/evaluate.py` 可复现受控窗口与交付对照。[审计结果](audit/results.json)

## 数据来源

本数据集取自 Wenting Zhao 等人发布的 *WildChat: 1M ChatGPT Interaction Logs in the Wild*。原始数据库采用 ODC Attribution License 1.0。包内附固定版本、逐会话来源、脱敏说明和原始许可。[WildChat 数据卡](https://huggingface.co/datasets/allenai/WildChat-1M) · [采样与改动记录](datasets/memy-public-long-v2/SOURCE.md) · [上游许可](datasets/memy-public-long-v2/upstream/LICENSE.md)
