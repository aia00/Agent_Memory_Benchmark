"""Read-only audit of the frozen Memy public long-dialogue suite. Python stdlib only."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
SUITE = HERE.parent / "datasets" / "memy-public-long-v2"
sys.path.insert(0, str(SUITE))
import bench

BUDGET = 2000

# Reviewer judgments for the 12 exact-match misses of last-pair, using only its actual delivery.
# These are illustrative, not a replacement for the original independent annotations.
REVIEW = {
    "w02-u26": ("equivalent", "U25", "plot3([0 255], [0 255], [0 255]",
                "原代码的线段三个坐标都从 0 同步到 255，已给出 R=G=B。"),
    "w03-u04": ("scope_unclear", "A3", "このヘアアクセサリー",
                "上一句中文得到了日文译文；这体现了做法，但这一轮引用里没有用户的持续翻译指令。"),
    "w03-u14": ("scope_unclear", "A13", "ヘアアクセサリー",
                "上一轮中译日提供了示范，能否据此认定已约定长期规则取决于判分口径。"),
    "w03-u22": ("scope_unclear", "U21", "翻译成日语",
                "用户刚说过翻成日语，但那句话直接指上一条商品文案；可用作本轮线索。"),
    "w05-u17": ("insufficient", "U16", "hindi and english mox names",
                "语言与例名俱在，品类没有明说。"),
    "w06-u16": ("insufficient", "A15", "baseline_bbox = draw.textbbox",
                "此处用于测量基线高度，无法确认用户对行宽测量方法和旧方法替换的明确要求。"),
    "w08-u18": ("insufficient", "A17", "Decision Interval",
                "这段提及调节间隔，未给出用户已经调到最大的操作事实。"),
    "w09-u16": ("equivalent", "A15", "茶叶品牌",
                "上一版给该品牌写的说明直接写出了产品品类。"),
    "w10-u20": ("insufficient", "A19", "principal parts",
                "可见片段在谈动词范式的历史，未写明先前的疑问是 supine 词干为何用于派生。"),
    "w10-u25": ("insufficient", "A24", 'derived from "scrip-"',
                "最近解释的是另一个拆法；要核查被质疑的早期说法，还缺旧回复。"),
    "w11-u43": ("equivalent", "A42", "Recording of the training session with vendors",
                "完整英文原句在助理上一轮回复中逐字重现。"),
    "w12-u19": ("insufficient", "U18", "Write this in Mandarin:",
                "只提供了普通话一侧，缺另一条商务表述。"),
}


def verify_manifest():
    manifest = SUITE / "SHA256SUMS"
    for line in manifest.read_text().splitlines():
        expected, name = line.split("  ", 1)
        assert sha256((SUITE / name).read_bytes()).hexdigest() == expected, name
    return sha256(manifest.read_bytes()).hexdigest()


def recent_users(c, dialogues):
    messages = [m for m in bench.replay(c, dialogues)["history"] if m["role"] == "user"]
    return {"id": c["id"],
            "evidence": [{"source": m["source"], "text": m["text"][:400]} for m in messages[-5:]]}


def experiment(cases, dialogues, refs):
    policies = {}
    for name in ("empty", "last-pair", "lexical", "recent-five-users", "oracle"):
        receipts = ([recent_users(c, dialogues) for c in cases] if name == "recent-five-users"
                    else list(bench.demo(cases, dialogues, refs, name, BUDGET)))
        score = bench.score(cases, dialogues, refs, receipts, BUDGET)
        policies[name] = {k: score[k] for k in ("required_history", "confirmed_history_hits",
                                                 "possible_additional_hits_for_review", "counts",
                                                 "delivered_chars_total")}
    return policies


def reference_age(c, ref):
    return min(max(c["turn"] - int(item["id"][1:]) for item in group)
               for group in ref["sources_any_of"])


def frozen_bundle_visible(case, ref, passages):
    def carries(item):
        source = f"{case['group']}:{item['id']}"
        return any(p["source"] == source and item["quote"] in p["text"] for p in passages)

    return any(all(carries(item) for item in bundle) for bundle in ref["sources_any_of"])


def added_reference_coverage(history, dialogues, refs, rounds):
    """Exact reference matches only. Complete a bundle using both window and delivered evidence."""
    counts = Counter()
    completed = []
    for case in history:
        packet = bench.replay(case, dialogues)
        window = packet["history"][-2 * rounds:] if rounds else []
        receipt = recent_users(case, dialogues)["evidence"]
        ref = refs[case["id"]]
        visible = frozen_bundle_visible(case, ref, window)
        delivered = frozen_bundle_visible(case, ref, receipt)
        counts["visible_before"] += visible
        counts["matched_again_in_receipt"] += visible and delivered
        if not visible and frozen_bundle_visible(case, ref, window + receipt):
            completed.append(case["id"])
    return {
        "history_slots": len(history),
        "visible_before": counts["visible_before"],
        "without_complete_bundle_before": len(history) - counts["visible_before"],
        "matched_again_in_receipt": counts["matched_again_in_receipt"],
        "newly_completed": len(completed),
        "newly_completed_ids": completed,
    }


def delivery_examples(cases, dialogues):
    """Replay controlled receipts against literal source material in three published queries."""
    results = []

    def check(cid, materials, rounds, sent):
        case = cases[cid]
        packet = bench.replay(case, dialogues)
        prior = {m["source"].split(":")[1]: m["text"] for m in packet["history"]}
        window = packet["history"][-2 * rounds:] if rounds else []
        visible = [packet["query"], *(m["text"] for m in window)]
        excerpts = [prior[source] if text is None else text for source, text in sent]
        assert all(text and text in prior[source] for (source, _), text in zip(sent, excerpts))
        assert sum(map(len, excerpts)) <= BUDGET
        missing, added = [], []
        for label, origin, fragment in materials:
            value = prior[origin] if fragment is None else fragment
            assert value and value in prior[origin]
            if not any(value in text for text in visible):
                missing.append(label)
                if any(value in text for text in excerpts):
                    added.append(label)
        results.append(dict(id=cid, visible_previous_rounds=rounds, delivery=sent,
                            missing_before=missing, supplied_by_delivery=added,
                            missing_after=[label for label in missing if label not in added]))

    both_texts = [("粤语版逐字文本", "A17", None), ("普通话版逐字文本", "A18", None)]
    labels_only = [("U17", "Write this in Cantonese:"), ("U18", "Write this in Mandarin:")]
    check("w12-u19", both_texts, 0, labels_only)
    check("w12-u19", both_texts, 0, [("A17", None)])
    check("w12-u19", both_texts, 0, [("A17", None), ("A18", None)])
    check("w12-u19", both_texts, 1, [("A18", None)])
    check("w12-u19", both_texts, 1, [("A17", None)])
    check("w12-u19", both_texts, 2, [])
    check("w12-u19", both_texts, 2, [("A18", None)])
    source = [("要翻译的中文原句", "U20", None)]
    check("w03-u21", source, 0, [("U20", None)])
    check("w03-u21", source, 1, [])
    english = [("英文培训原句", "U40", "Recording of the training session with vendors")]
    check("w11-u43", english, 0, [("A42", english[0][2])])
    check("w11-u43", english, 1, [])
    return results


def source_day(c, source, messages):
    """Assign only certain UTC dates. A user message lies between public reply timestamps."""
    n = int(source[1:])
    if n == c["turn"]:
        return "current"
    day = c["previous_reply_utc"][:10]
    latest = messages[2*n-1]["observed_utc"][:10]
    if latest < day:
        return "earlier_day"
    if source.startswith("A") and latest == day:
        return "same_day"
    earliest = messages[2*n-3]["observed_utc"][:10] if n > 1 else None
    return "same_day" if earliest == latest == day else "uncertain"


def later_day_checks(cases, dialogues, refs):
    traces = bench.read_json(SUITE / "evaluator/trajectories.json")
    edited = {x["case"] for x in traces if x["kind"] == "repeated_edit"}
    result = []
    for t in traces:
        if t["kind"] != "same_task_later_day":
            continue
        cid = t["case"]
        c, ref = cases[cid], refs[cid]
        bundles = [[source_day(c, q["id"], dialogues[c["group"]]) for q in bundle]
                   for bundle in ref["sources_any_of"]]
        if ref["decision"] == "current":
            status = "current"
        elif any(all(day == "same_day" for day in group) for group in bundles):
            status = "has_same_day_support"
        elif all("earlier_day" in group for group in bundles):
            status = "all_reference_bundles_need_earlier_day"
        else:
            status = "uncertain"
        result.append(dict(id=cid, status=status, repeated_edit=cid in edited, dates_by_bundle=bundles))
    return result


def inspect_recent(cases, dialogues, refs):
    receipts = list(bench.demo(cases, dialogues, refs, "last-pair", BUDGET))
    result = bench.score(cases, dialogues, refs, receipts, BUDGET)
    misses = {v["id"] for v in result["items"] if v["outcome"] == "needs_reading"}
    assert misses == set(REVIEW)
    by_id = bench.indexed(receipts)
    audit = []
    for cid, (finding, source, quote, note) in REVIEW.items():
        sid = cid.split("-")[0] + ":" + source
        assert any(s["source"] == sid and quote in s["text"] for s in by_id[cid]["evidence"])
        audit.append(dict(id=cid, finding=finding, source=sid, quote=quote, note=note))
    return audit


def probes(cases, dialogues, refs):
    """Counterexamples use the answer key intentionally to test grading, never for retrieval."""
    def run(cid, excerpts=(), summary=""):
        c = cases[cid]
        messages = {m["id"]:m["text"] for m in dialogues[c["group"]]}
        evidence = [{"source":f"{c['group']}:{source}", "text":quote or messages[source]}
                    for source, quote in excerpts]
        packet = {"id":cid,"evidence":evidence,"summary":summary}
        result = bench.score([c], dialogues, refs, [packet], BUDGET)
        return result["items"][0]

    guide = "Write this in "
    experiments = {
        "language_labels_only":run("w12-u19",[("U17",guide+"Cantonese:"),("U18",guide+"Mandarin:")]),
        "both_actual_translations":run("w12-u19",[("A17",None),("A18",None)]),
        "correct_quote_with_contradictory_summary":run("w02-u26",[("U24","对角线上的RGB值都相等")],
                                                       "对角线上三个通道的值必须互不相等。"),
        "acknowledged_uncertainty":run("w08-u17",summary="用户怀疑在主循环外运行，尚无日志核验。"),
        "unsupported_certainty":run("w08-u17",summary="已有运行日志证实在主循环外运行。"),
    }
    history = [c for c in cases.values() if refs[c["id"]]["decision"] == "history"]
    receipts = [{"id":c["id"],"evidence":[],"summary":refs[c["id"]]["answer"]} for c in history]
    summary_result = bench.score(history, dialogues, refs, receipts, BUDGET)
    experiments["reference_answers_as_uncited_summaries"] = summary_result["counts"]["history"]
    return experiments


def main():
    cases, dialogues = bench.load_suite()
    by_id = bench.indexed(cases)
    refs = bench.indexed(bench.read_lines(SUITE / "evaluator/gold.jsonl"))
    history = [c for c in cases if refs[c["id"]]["decision"] == "history"]
    ages = {c["id"]:reference_age(c,refs[c["id"]]) for c in history}
    design = bench.read_json(SUITE / "evaluator/design.json")
    domains = Counter(v["domain"] for v in design.values())
    result = {
        "frozen_manifest_sha256": verify_manifest(), "validation": bench.validate(),
        "budget_chars_per_query": BUDGET, "dialogues_by_domain": domains,
        "historical_slots": len(history), "age_by_history_slot": ages,
        "visibility_by_full_rounds": {str(k):sum(d <= k for d in ages.values()) for k in (1,3,5,10,20)},
        "recent_five_users_added_frozen_reference_coverage": {
            str(k): added_reference_coverage(history, dialogues, refs, k) for k in (0, 1, 3)
        },
        "controlled_delivery_examples": delivery_examples(by_id, dialogues),
        "sufficient_single_excerpt": sum(any(len(s)==1 for s in refs[c["id"]]["sources_any_of"]) for c in history),
        "sufficient_user_only": sum(any(all(i["id"].startswith("U") for i in bundle)
                                      for bundle in refs[c["id"]]["sources_any_of"]) for c in history),
        "later_day": later_day_checks(by_id, dialogues, refs),
        "last_pair_semantic_review": inspect_recent(cases, dialogues, refs),
        "grading_probes": probes(by_id, dialogues, refs),
        "tiers": {}
    }
    for tier, level in bench.TIERS.items():
        subset = [c for c in cases if c["tier"] <= level]
        result["tiers"][tier] = {"costs":bench.costs(subset,dialogues),
                                 "policies":experiment(subset,dialogues,refs)}
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__ == "__main__":
    main()
