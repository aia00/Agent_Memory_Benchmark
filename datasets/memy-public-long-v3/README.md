# Memy 公开长对话 v3

v3 测一件事：提问时，记忆系统给 agent 补到了哪些必要信息。输入来自 v2 的 13 条 WildChat 线程、40 个原始请求。窗口是实验条件。原记录没有 Memy 会话 ID，也没有真实宿主窗口。用窗口测到的差异不能外推到某个宿主的线上效果。[原文、来源和许可](../memy-public-long-v2/SOURCE.md)

## 一道题怎么重放

第 n 轮前，宿主可见最近 W 个完整问答和当前问题。W 取 0、1、3、5。再早的轮次才交给记忆系统。默认在相邻助理回复相隔**严格超过 6 小时**时切会话，也支持按 UTC 日期切分和保留原线程。窗口起点总是另加一道边界。原始线程之间独立。

用户发言没有时间戳。每个已完成问答取实际助理回复的日期；最后只发布了用户提问，沿用最近会话，此处没有下一条助理回复可用来判定切分。静态会话表是预设的模拟条件。查询输入止于上一条助理回复，不含当轮回复、下一条回复时间、编者的追问或标准出处。每次导出的历史前缀都可以对回 v2 原文。

在本目录用 Python 3.9 或更新版本运行。所有命令只用标准库。

~~~sh
python3 -B bench.py validate
python3 -B segment.py --split gap --gap-hours 6 --out /tmp/sessions.json
python3 -B bench.py export --tier standard --panel dev --window 3 --split gap:6 --out /tmp/inputs.jsonl
python3 -B bench.py stats --panel all
python3 -B bench.py demo --tier standard --window 3 --baseline oracle --out /tmp/oracle.jsonl
python3 -B bench.py score --tier standard --window 3 --receipts /tmp/oracle.jsonl
~~~

每行输入包含题号、原始提问、上一条回复时间、窗口、可入库的先前会话和当前会话 ID。每条来自原文的消息保留来源编号、角色、文字和可观测时间。visible 仅列完整问答，当前问题在 query 中。history 保留 v2 的完整前缀供旧调用方使用。算法只从 prior_sessions 入库，查询时排除 current_session。来源编号永久按原线程计，窗口边界前的同一个自然会话可分批追加。若一次回放在自然会话中间另开窗口，当前模拟会话的名字带 @ 和窗口起始轮号。[冻结的默认会话表](inputs/sessions.json)

## 哪些题有人工标注

40 题原有判分点均逐字迁移。迁移项的 kind 统一填 fact，占位分类没有经过新的语义审定。2 项原判为缺证，保留在 evidence_missing 中，不计为可补项。4 条版本检查保留旧版和更新版的原始引文。

16 题列入优先盲标，其中包含 12 道当前事实足够题、5 道跨日续做题和逐字比较两段文本的题，去重后为 16 题。这些题初始状态为 pending。其余 24 题保留 v2-single 单项标记。报告分列标注层级。正式导出、对照和评分只使用已就绪的题；导出时加 --include-pending 可为校对查看全部输入。校验报告单列挂起题，评分器拒绝把这些题的回执加入分母。[复核题号](evaluator/annotation-queue.json) · [迁移标注](evaluator/gold-v3.jsonl)

~~~sh
python3 -B annotate.py packet --out /tmp/blind.jsonl
python3 -B annotate.py packet --format html --out /tmp/blind.html --template-out /tmp/template.jsonl
python3 -B annotate.py packet --ids w11-u07 w12-u19 --out /tmp/two.jsonl
python3 -B annotate.py merge --a /tmp/panel-a.jsonl --b /tmp/panel-b.jsonl --out /tmp/merged
~~~

两名标注者各自读原始请求、W=3 的窗口和更早的对话，独立填写 template。包里不含 v2 判分点。每项给独立编号、kind、answer 和 sources_any_of；每组内所有引文必须同时满足，任意一组即可。允许的类别为 fact、constraint、material、decision、assistant_claim。背景单独写入 background。历史本身缺少证据时填 evidence_missing。superseded 用 item 指向对应的必要项或背景项，附 older 引文和可选 updated 引文。每条引文用原线程内的发言编号 id 和逐字 quote。本轮原话也可以作出处。无任何必要项时填写 no_required_reason，完成后署名 completed_by。

对每个 W 检查窗内同义复述。把需要改判的项写入模板的 window_paraphrase_check，字段为 id、window、item、visible、reason 和 evidence。判为已可见时，evidence 要引用当前窗口或提问里的文字。两份人工标注逐项比较，有差别即保留分歧。用 --decisions 传入裁决后的完整标注和 reason，可重放合并。合并结果写入单独目录；审核后发布 gold-v3.jsonl 与 window-overrides.json，重新运行 bench.py freeze 和 validate。migrate.py --out 只向空目录写入原始迁移结果。

## 回执与评分

每题一行 JSON。必填 id 和 evidence，evidence 中每条含完整 source（例如 w02:U24）和实际交付的 text。可附 window、split、summary、raw、unmapped_chars、latency_ms、ingest_chars。提供 raw 时按实际完整字符串的 Unicode 字符数计预算，默认 2,000。引用必须是窗外原发言和 raw 中的子串；可附字符偏移 start，重复文字需有各自位置。unmapped_chars 等于实际交付字符数减去已归属引文的字符数。未提供 raw 的旧回执按引文加摘要计数。

逐项核对窗口和当前问题里的已标引文，允许有人工确认的窗口覆盖修正。尚缺的每一项可以由多条送达引文与窗口中的材料合用。一题全部缺项在截止前送到才算补齐，同时报告部分补到几项、逐项召回、无缺项题安静率和非空字符数、重复字符数、旧版单独出现或与新版同现的次数、背景项命中。纯缺证题单列，无分母时比率为 null。引文里和窗内任一消息或原问题逐字重复的片段计重复字符，真实的重复推送只增加开销。资料编号、未展开的检索候选和未映射字符都不会自动命中。

~~~sh
python3 -B bench.py review --tier standard --window 3 --receipts /tmp/run.jsonl --out /tmp/to-read.jsonl
python3 -B bench.py apply-review --tier standard --window 3 --receipts /tmp/run.jsonl --decisions /tmp/read.jsonl
python3 -B bench.py compare --tier standard --window 3 --a /tmp/run-a.jsonl --b /tmp/run-b.jsonl
~~~

人工判断填写 reviewer、reason、verdict，取 equivalent、not_equivalent 或 contradicts。review_key 将判断绑定到这次回执、请求、窗口、标注和预算。报告并列“自动确认”和“含人工复核”，同时给出未读项数。compare 可分别传 --review-a、--review-b，逐题列出 B 相对 A 的改对与改错，再按整条原线程成对重采样 4,000 次。独立有缺项的线程少于两条时区间留空。任何一档少于 30 个缺项，均仅适合查个案，不适合比较。

## 开发、验收与扩充

9 段 dev、4 段 test，两侧都有中文和英文。quick 全部来自 dev。日常运行默认 dev。**test 只在算法定型、预算和参数锁定后跑一次。** 这是对已公开 v2 线程重新划分的保留集，整条对话已有公开历史；新收集的独立会话更适合最终确认。对照包括留空、窗口外最后一轮、窗口外最近五条用户发言（每条至多 400 字符）、词面检索和读取标准出处的 oracle。[分组清单](evaluator/splits.json)

v2 报告所有历史判分点的引用命中，v3 报告指定 W 的缺项补齐，两代分数不能直接比较。只有 --split none --window 99 是兼容入口，会将 export、demo、score 和 stats 原样交给冻结的 v2，包括原来的档位。

扩充沿用同一 WildChat 修订和上游筛选，另外要求至少跨两个 UTC 日期，且用户发言中有改值或撤回措辞。候选文件只列公开行号、哈希、轮号等定位信息。人工确认任务关联、许可、脱敏及真实必要项后才能加入评测。扩充目标为至少 30 段独立对话、W=3 至少 100 个缺项，候选数量不计作题库规模。[候选清单](upstream/candidates.jsonl) · [筛选脚本](upstream/candidates.py) · [固定修订与采样页](../memy-public-long-v2/upstream/sampling.json)
