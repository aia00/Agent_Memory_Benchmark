# Agent Memory Benchmark

**v3 用显式宿主窗口衡量记忆系统给 agent 新增补齐了什么。** 窗口保留 0、1、3 或 5 轮，窗口外的旧记录模拟先前会话。冻结出处决定自动缺项，窗内同义复述由人复核。13 条真实线程上的会话边界属于实验设定。40 道原题中有 24 道可按迁移标注计分，另 16 道等待独立人工标注。[v3 数据、计分与盲标工具](datasets/memy-public-long-v3/README.md)

## 冻结的 v2

v2 适合检查同一段长对话里的漏引、错引和旧版本。每段原始对话按一个会话入库时，26 个需要历史的标准出处全在当前会话。下文保留 v2 的档位和复现步骤。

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

在仓库根目录运行 `python3 -B audit/session_scope.py` 可逐题检查会话排除的影响。假定宿主已提供当前会话最近 3 轮，两种划分下都有 19 个判分点的已标出处在窗口内。按 UTC 日期人为切分后，有 2 个窗口外判分点可从较早日期补到已标引文。实际新增补齐由送达回执核对，当前发布包没有 Memy 实跑回执。[会话划分、分母与回执用法](audit/README.md#prompt-scope) · [逐题结果](audit/session_scope.json)

## 数据来源

本数据集取自 Wenting Zhao 等人发布的 *WildChat: 1M ChatGPT Interaction Logs in the Wild*。原始数据库采用 ODC Attribution License 1.0。包内附固定版本、逐会话来源、脱敏说明和原始许可。[WildChat 数据卡](https://huggingface.co/datasets/allenai/WildChat-1M) · [采样与改动记录](datasets/memy-public-long-v2/SOURCE.md) · [上游许可](datasets/memy-public-long-v2/upstream/LICENSE.md)
