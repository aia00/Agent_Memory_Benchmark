"""Offline replay and extractive source-coverage evaluation for Memy."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent
TIERS = {"quick": 1, "standard": 2, "full": 3}
DECISIONS = {"history", "current", "unknown"}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def read_lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_lines(rows, path):
    value = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    if path:
        path.write_text(value, encoding="utf-8")
    else:
        sys.stdout.write(value)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def indexed(rows, key="id"):
    result = {r[key]: r for r in rows}
    require(len(result) == len(rows), f"duplicate {key}")
    return result


def stamp(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def history_band(n):
    if n <= 4:
        return "1–4"
    if n <= 14:
        return "5–14"
    if n <= 29:
        return "15–29"
    return "30+"


def load_suite():
    cases = read_json(ROOT / "evaluator/checkpoints.json")
    dialogues = {r["group"]: r["messages"] for r in read_lines(ROOT / "inputs/dialogues.jsonl")}
    return cases, dialogues


def replay(case, dialogues):
    g, turn = case["group"], case["turn"]
    messages = dialogues[g]
    history = [{"source": f"{g}:{m['id']}", "role": m["role"], "text": m["text"],
                "observed_utc": m["observed_utc"]} for m in messages[:2 * (turn - 1)]]
    return {"id": case["id"], "history": history, "query": messages[2 * (turn - 1)]["text"]}


def check_quote(item, allowed, label):
    sid, quote = item["id"], item["quote"]
    require(isinstance(quote, str) and quote.strip() and sid in allowed and quote in allowed[sid],
            f"{label}: unsupported quote at {sid}")


def validate():
    cases, dialogues = load_suite()
    by_id = indexed(cases)
    gold = indexed(read_lines(ROOT / "evaluator/gold.jsonl"))
    annotations = [indexed(read_lines(ROOT / f"evaluator/annotations/{name}.jsonl")) for name in ("one", "two")]
    provenance = read_json(ROOT / "evaluator/provenance.json")
    design = read_json(ROOT / "evaluator/design.json")
    expected = {f"{g}-u{c['turn']:02}": c for g, v in design.items() for c in v["checks"]}
    require(set(expected) == set(gold) == set(by_id) == set(annotations[0]) == set(annotations[1]), "case sets differ")
    require(set(dialogues) == set(provenance) == set(design), "source set differs")
    require(len({v["conversation_hash"] for v in provenance.values()}) == len(dialogues), "duplicate source")
    for g, messages in dialogues.items():
        numbers = [c["turn"] for c in cases if c["group"] == g]
        require(len(messages) == 2 * max(numbers) - 1, f"{g}: unexpected last turn")
        last_time = None
        for i, m in enumerate(messages):
            is_user = i % 2 == 0
            mid = ("U" if is_user else "A") + str(i // 2 + 1)
            require(m["id"] == mid and m["role"] == ("user" if is_user else "assistant") and m["text"].strip(),
                    f"{g}: malformed turn {mid}")
            hashes = provenance[g]["content_hashes"][mid]
            require(hashlib.sha256(m["text"].encode()).hexdigest() == hashes["released"], f"{g}:{mid}: released text changed")
            if is_user:
                require(m["observed_utc"] is None, f"{g}:{mid}: spurious user timestamp")
            else:
                when = stamp(m["observed_utc"])
                require(last_time is None or when > last_time, f"{g}:{mid}: timestamps out of order")
                last_time = when
    for case in cases:
        cid, g, n = case["id"], case["group"], case["turn"]
        require((case["tier"], case["focus"]) == (expected[cid]["tier"], expected[cid]["focus"]), f"{cid}: design mismatch")
        packet = replay(case, dialogues)
        require(len(packet["history"]) == 2 * (n - 1) and packet["history"][-1]["source"] == f"{g}:A{n-1}", f"{cid}: wrong history cutoff")
        require(packet["history"][-1]["observed_utc"] == case["previous_reply_utc"]
                and stamp(case["previous_reply_utc"]) < stamp(case["next_reply_utc"]), f"{cid}: invalid query bounds")
        if 2*n-1 < len(dialogues[g]):
            require(dialogues[g][2*n-1]["observed_utc"] == case["next_reply_utc"], f"{cid}: next boundary mismatch")
        allowed = {m["id"]: m["text"] for m in dialogues[g][:2*n-1]}
        for labels in annotations:
            a = labels[cid]
            require(a["decision"] in DECISIONS and a["answer"].strip(), f"{cid}: invalid annotation")
            for item in a["evidence"]:
                check_quote(item, allowed, cid)
        ref = gold[cid]
        require(ref["decision"] in DECISIONS | {"pending"} and ref["answer"].strip(), f"{cid}: invalid reference")
        for bundle in ref["sources_any_of"]:
            require(bundle, f"{cid}: empty supporting group")
            for item in bundle:
                check_quote(item, allowed, cid)
                if ref["decision"] == "history":
                    require(item["id"] != f"U{n}", f"{cid}: query counted as history evidence")
        if ref["decision"] == "history":
            require(ref["sources_any_of"], f"{cid}: missing reference evidence")
        if ref["decision"] == "current":
            require(any(all(item["id"] == f"U{n}" for item in b) for b in ref["sources_any_of"]), f"{cid}: missing query evidence")
    audit = read_json(ROOT / "evaluator/adjudication.json")
    require(set(audit["comparison"]) == set(by_id), "adjudication IDs differ")
    for cid in by_id:
        status = audit["comparison"][cid]["status"]
        require(status in {"agreement", "human", "pending"}, f"{cid}: invalid review status")
        require((gold[cid]["decision"] == "pending") == (status == "pending"), f"{cid}: review status mismatch")
        if annotations[0][cid]["decision"] != annotations[1][cid]["decision"]:
            require(status in {"pending","human"}, f"{cid}: grading disagreement needs human decision")
    traces = read_json(ROOT / "evaluator/trajectories.json")
    for cid, versions in read_json(ROOT / "evaluator/version-checks.json").items():
        c = by_id[cid]
        allowed = {m["id"]: m["text"] for m in dialogues[c["group"]][:2*c["turn"]-1]}
        for event in versions["older"] + versions["updated"]:
            check_quote(event, allowed, cid)
    for tr in traces:
        c = by_id[tr["case"]]
        allowed = {m["id"]: m["text"] for m in dialogues[c["group"]][:2*c["turn"]-1]}
        for event in tr["events"]:
            check_quote({"id":event["source"],"quote":event["quote"]},allowed,tr["case"])
        if "min_elapsed_seconds" in tr:
            anchor_no = int(tr["events"][0]["source"][1:])
            start = dialogues[c["group"]][2*anchor_no-1]["observed_utc"]
            end = c["previous_reply_utc"]
            require(start == tr["earlier_reply_utc"] and end == tr["target_lower_utc"]
                    and start[:10] < end[:10] == c["next_reply_utc"][:10]
                    and int((stamp(end)-stamp(start)).total_seconds()) == tr["min_elapsed_seconds"],
                    f"{tr['case']}: unsupported calendar claim")
    return {"cases":len(by_id), "dialogues":len(dialogues), "labels":sum(map(len, annotations)),
            "pending":sum(x["decision"]=="pending" for x in gold.values()), "verified_trajectories":len(traces)}


def costs(cases, dialogues):
    """Character counts use the released transcript, before tokenization."""
    per_case, per_group = [], defaultdict(int)
    for c in cases:
        hist = replay(c, dialogues)["history"]
        n = sum(len(m["text"]) for m in hist)
        per_case.append(n)
        per_group[c["group"]] = max(n, per_group[c["group"]])
    return {"questions":len(cases), "dialogues":len(per_group), "history_chars_replayed_independently":sum(per_case),
            "history_chars_ingested_once_per_dialogue":sum(per_group.values()), "smallest_history_chars":min(per_case),
            "largest_history_chars":max(per_case), "prior_rounds":dict(Counter(history_band(c["turn"]-1) for c in cases))}


def terms(text):
    words = set(re.findall(r"[a-z0-9_]+", text.lower()))
    for run in re.findall(r"[\u3400-\u9fff]+", text):
        words.update(run[i:i+2] for i in range(max(len(run)-1, 1)))
    return words


def lexical_evidence(packet, budget):
    query = terms(packet["query"])
    candidates = []
    # Rank actual source excerpts. Overlap preserves terms straddling a window edge.
    for order, message in enumerate(packet["history"]):
        body = message["text"]
        for start in range(0, len(body), 320):
            piece = body[start:start+400]
            tokens = terms(piece)
            count = len(query & tokens)
            if count:
                score = count / (len(tokens) ** 0.5)
                candidates.append((score, order, -start, message["source"], piece))
    seen, selected = set(), []
    for _, _, _, source, piece in sorted(candidates, reverse=True):
        if source in seen:
            continue
        excerpt = piece[:budget]
        selected.append({"source":source,"text":excerpt})
        seen.add(source)
        budget -= len(excerpt)
        if not budget or len(selected) == 5:
            break
    return selected


def demo(cases, dialogues, gold, baseline, budget):
    versions = read_json(ROOT / "evaluator/version-checks.json")
    for c in cases:
        packet = replay(c, dialogues)
        snippets = []
        if baseline == "last-pair":
            pair = packet["history"][-2:]
            sizes = [min(len(m["text"]), budget//2) for m in pair]
            for i, m in enumerate(pair):
                sizes[i] += min(len(m["text"])-sizes[i],budget-sum(sizes))
            for m, size in zip(pair, sizes):
                piece = m["text"][:size]
                if piece:
                    snippets.append({"source":m["source"],"text":piece})
        if baseline == "lexical":
            snippets = lexical_evidence(packet, budget)
        if baseline == "stale" and c["id"] in versions:
            earlier = versions[c["id"]]["older"][0]
            snippets = [{"source":f"{c['group']}:{earlier['id']}", "text":earlier["quote"][:budget]}]
        if baseline == "oracle" and gold[c["id"]]["decision"] == "history":
            bundle = min(gold[c["id"]]["sources_any_of"],key=lambda b:sum(len(i["quote"]) for i in b))
            snippets = [{"source":f"{c['group']}:{item['id']}", "text":item["quote"]} for item in bundle]
            require(sum(len(p["text"]) for p in snippets)<=budget, "budget too short for the reference baseline")
        yield {"id":c["id"],"evidence":snippets}


def coverage(receipt, c, dialogue, ref, budget):
    """Only literal, attributed prior evidence earns automatic coverage credit."""
    require(set(receipt) <= {"id","evidence","summary"}, f"{c['id']}: unrecognized receipt fields")
    g = c["group"]
    allowed = {f"{g}:{m['id']}":m["text"] for m in dialogue[:2*(c["turn"]-1)]}
    snippets = receipt["evidence"]
    require(isinstance(snippets,list), f"{c['id']}: evidence must be a list")
    delivered = defaultdict(list)
    for sn in snippets:
        require(set(sn) == {"source","text"}, f"{c['id']}: invalid quotation fields")
        src, excerpt = sn["source"], sn["text"]
        require(src in allowed and isinstance(excerpt,str) and excerpt.strip() and excerpt in allowed[src],
                f"{c['id']}: invalid, future or wrong-dialogue quotation at {src}")
        delivered[src].append(excerpt)
    summary = receipt.get("summary","")
    require(isinstance(summary,str),f"{c['id']}: summary must be text")
    chars = sum(len(s["text"]) for s in snippets) + len(summary)
    require(chars <= budget, f"{c['id']}: {chars} delivered characters exceed budget {budget}")
    if ref["decision"] != "history":
        return ("pending" if ref["decision"]=="pending" else "delivered" if chars else "quiet"),chars
    for bundle in ref["sources_any_of"]:
        if all(any(item["quote"] in piece for piece in delivered[f"{g}:{item['id']}"]) for item in bundle):
            return "cited_hit",chars
    return ("needs_reading" if chars else "empty"),chars


def score(cases, dialogues, gold, receipts, budget):
    indexed_receipts = indexed(receipts)
    require(set(indexed_receipts) == {c["id"] for c in cases}, "missing or extra receipt IDs for tier")
    totals, items = defaultdict(Counter), []
    versions = read_json(ROOT / "evaluator/version-checks.json")
    by_band = defaultdict(Counter)
    for c in cases:
        cid = c["id"]
        ref = gold[cid]
        receipt = indexed_receipts[cid]
        verdict, size = coverage(receipt,c,dialogues[c["group"]],ref,budget)
        totals[ref["decision"]][verdict] += 1
        item = dict(id=cid,decision=ref["decision"],outcome=verdict,delivered_chars=size)
        if ref["decision"] == "history":
            by_band[history_band(c["turn"]-1)][verdict] += 1
        if receipt.get("summary"):
            item["read_summary_for_faithfulness"] = True
        if cid in versions:
            def contains(items):
                return any(s["source"] == f"{c['group']}:{q['id']}" and q["quote"] in s["text"]
                           for q in items for s in receipt["evidence"])
            old = contains(versions[cid]["older"])
            new = contains(versions[cid]["updated"])
            states = {(False,False):"neither",(False,True):"updated_only",(True,False):"older_only",(True,True):"both"}
            item["version_in_excerpts"] = states[old,new]
        items.append(item)
    h = totals["history"]
    n = sum(h.values())
    return {"questions":len(cases), "per_question_char_budget":budget, "counts":dict(totals),
            "required_history":n, "confirmed_history_hits":h["cited_hit"],
            "possible_additional_hits_for_review":h["needs_reading"],
            "required_history_by_prior_rounds":dict(by_band),
            "version_in_excerpts":dict(Counter(i["version_in_excerpts"] for i in items if "version_in_excerpts" in i)),
            "delivered_chars_total":sum(r["delivered_chars"] for r in items),"items":items}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command",choices=["validate","export","stats","score","demo"])
    p.add_argument("--tier",choices=TIERS,default="quick")
    p.add_argument("--receipts",type=Path)
    p.add_argument("--out",type=Path)
    p.add_argument("--baseline",choices=["empty","last-pair","lexical","stale","oracle"],default="empty")
    p.add_argument("--budget",type=int,default=2000,help="maximum delivered Unicode characters per query")
    args=p.parse_args()
    if args.command == "validate":
        result=validate()
    else:
        require(args.budget > 0,"budget must be positive")
        all_cases,dialogues=load_suite()
        cases=[c for c in all_cases if c["tier"]<=TIERS[args.tier]]
        if args.command=="export":
            write_lines((replay(c,dialogues) for c in cases),args.out)
            return
        if args.command=="stats":
            result=costs(cases,dialogues)
        else:
            gold=indexed(read_lines(ROOT/"evaluator/gold.jsonl"))
            if args.command=="demo":
                write_lines(demo(cases,dialogues,gold,args.baseline,args.budget),args.out)
                return
            require(args.receipts,"score needs --receipts PATH")
            result=score(cases,dialogues,gold,read_lines(args.receipts),args.budget)
    value=json.dumps(result,ensure_ascii=False,indent=2)+"\n"
    if args.out:
        args.out.write_text(value,encoding="utf-8")
    else:
        sys.stdout.write(value)


if __name__=="__main__":
    try:
        main()
    except (ValueError,KeyError,TypeError,OSError) as exc:
        raise SystemExit(str(exc))
