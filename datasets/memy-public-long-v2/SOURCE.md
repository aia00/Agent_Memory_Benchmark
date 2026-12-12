# 来源与采样

本包取自 Allen Institute for AI 等公开发布的 **WildChat**。Wenting Zhao、Xiang Ren、Jack Hessel、Claire Cardie、Yejin Choi、Yuntian Deng 在 *WildChat: 1M ChatGPT Interaction Logs in the Wild*（ICLR 2024）中说明了用户同意收集后形成的真实 ChatGPT 交互。用户一侧是公开日志中实际提交的消息，另一侧是当时的模型回复。公开记录无法验证每句话的原创作者，也不用于统计独立自然人数。[论文](https://openreview.net/forum?id=Bl8u7ZRlbM) · [官方数据卡](https://huggingface.co/datasets/allenai/WildChat-1M)

使用 Hugging Face 的 `allenai/WildChat-1M`、`default/train`，固定修订 `f12f35c1a0a6084770f68fa40a6167d36b1984e1`。该公开数据库按 ODC Attribution License 1.0 发布。上游许可说明单项内容可能有独立权利。包内保留原始许可、逐会话出处及改动记录，略去了与判分无关的一段引用源码，并缩短了培训手册摘录。分发本包或基于它形成的公开结果时应保留 WildChat 署名和上游许可信息。[固定版本](https://huggingface.co/datasets/allenai/WildChat-1M/tree/f12f35c1a0a6084770f68fa40a6167d36b1984e1) · [上游原始许可](upstream/LICENSE.md) · [ODC-BY 1.0](https://opendatacommons.org/licenses/by/1-0/)

## 怎么选的

1. 从公开接口分 48 页读取中、英文长会话候选。请求条件含上游 `redacted=false`、英语至少 18 轮、中文至少 16 轮；上游的脱敏字段只是一个筛选条件，不视为无隐私信息的保证。读取 2,159 条候选记录，2,027 条通过角色交替、文本完整、非空、上游毒性标记及助理时间顺序筛选。
2. 排除明显身份信息、敏感话题和过长的单条会话，按开头两轮的文本摘要去重，得到 1,083 个候选。先用改写用词和回复间隔定位，再逐轮核对是否改的是同一件事以及当前问题是否确实来自用户。最终选入 13 段，中文 7 段、英文 6 段。这个定向流程会偏向能观察到修改和停顿的任务，以上比例不能外推到所有聊天。采样页号随包列出。[取样页与行号](upstream/sampling.json)
3. 保留每题整个历史轮序，普通追问与长期追问均取原消息，没有拼接不同聊天，也没有人工编写用户问题。包内 635 条已发布发言有 58 条做过替换或节选，包括客户称呼、街区、施工日期、示例姓名、文件路径、系统或企业名和手册内容。对保留的每一条发言分别记录上游文本和发布文本的 SHA-256，是可核对文本版本的校验值。原始浏览器请求头、地区、IP 或其散列等字段均不进入题包。
4. 用户消息的原始时间字段在这 13 段中均为空。每个提问只能确定在上一条与本轮助理回复之间。跨日标签还有两个条件：目标提问的上下界均在同一、更晚的 UTC 日期，以及早先和目标发言在内容上明确接续同一任务。最短经过时间取“目标提问的下界减去早期用户发言的上界”。这个值衡量两条发言的间隔，不能说明用户连续离开了多久，也不能换算为用户本地日期。
5. 题库冻结后，用公开行号逐条独立取回 13 段会话，核对会话标识、635 条发布发言的原文与处理后校验值、40 题的时间边界。逐题导出、双标、校准和评分可以完全离线进行。[逐会话出处与校验值](evaluator/provenance.json) · [独立回查记录](upstream/verified.json)

要再次核对公开来源，可联网运行 `python3 -B upstream/verify_public.py`。程序只请求公开行号，仅保存到标准输出。若公开浏览器已更新版本，会指出版本差异，便于用固定修订的文件复查。离线运行 `python3 bench.py validate` 可检查本地发布文本、证据引文、裁决、顺序与时间边界。

公开版的脱敏表按每条原始消息的 Unicode 字符位置记录替换区间，区间起点从 0 计，终点不包含在内。重放前后均核对固定版本的文本校验值。[替换区间](upstream/redactions.json) · [处理脚本](upstream/build_inputs.py)
