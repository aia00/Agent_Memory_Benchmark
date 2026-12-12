"""Offline public-long v3 CLI. The stable adapter boundary is export/receipts JSONL."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

from baselines import NAMES, baseline
from compare import compare
from grading import review_packet, score
from suite import (
    ROOT,
    V2,
    EVAL,
    WINDOWS,
    Suite,
    index,
    lines,
    read,
    require,
    split_policy,
    v2,
    validate_label,
    write,
    write_lines,
)

V2_MANIFEST = "d46ab249b53f497ab43bd03f2d682d867c44d18da9d4dbf3c7ea5886ef419bca"


def manifest(root):
    return {
        p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
        and not {"__pycache__", ".ruff_cache", ".pytest_cache"}.intersection(p.parts)
        and p.name != "SHA256SUMS"
        and p.suffix != ".pyc"
    }


def validate(s, verify=True):
    v2.validate()
    require(
        sha256((V2 / "SHA256SUMS").read_bytes()).hexdigest() == V2_MANIFEST, "changed v2 manifest"
    )
    for line in (V2 / "SHA256SUMS").read_text().splitlines():
        checksum, name = line.split("  ", 1)
        require(sha256((V2 / name).read_bytes()).hexdigest() == checksum, f"changed v2 {name}")
    require(set(s.gold) == set(s.by_id), "v3 labels differ from inputs")
    panels = s.splits
    require(
        len(panels["dev"] + panels["test"]) == len(s.dialogues)
        and set(panels["dev"] + panels["test"]) == set(s.dialogues),
        "panels overlap or omit dialogues",
    )
    require(
        all(s.by_id[c]["group"] in panels["dev"] for c in panels["quick"]), "quick contains holdout"
    )
    require(
        read(ROOT / "inputs/sessions.json") == Suite("gap:6").schedule,
        "stored session schedule differs",
    )
    for c in s.cases:
        validate_label(s.gold[c["id"]], c, s.dialogues)
    for policy in ("none", "utc-day", "gap:6"):
        variant = Suite(policy)
        for c in variant.cases:
            for w in WINDOWS:
                p = variant.packet(c, w)
                prior = [m for seg in p["prior_sessions"] for m in seg["messages"]]
                require(
                    prior + p["visible"] == p["history"] == v2.replay(c, s.dialogues)["history"],
                    f"{c['id']}: wrong partition/cutoff",
                )
                require(
                    len({m["source"] for m in p["history"]}) == 2 * (c["turn"] - 1)
                    and all(seg["session"] != p["current_session"] for seg in p["prior_sessions"]),
                    "session overlap",
                )
                require(len(p["visible"]) == 2 * min(w, c["turn"] - 1), "window length")
    if verify:
        frozen = {
            line.split("  ", 1)[1]: line.split("  ", 1)[0]
            for line in (ROOT / "SHA256SUMS").read_text().splitlines()
        }
        actual = manifest(ROOT)
        require(
            all(actual.get(name) == h for name, h in frozen.items())
            and all(
                name in frozen
                for name in (
                    "evaluator/gold-v3.jsonl",
                    "evaluator/window-overrides.json",
                    "inputs/sessions.json",
                    "bench.py",
                )
            ),
            "v3 manifest mismatch",
        )
    return {
        "cases": len(s.cases),
        "dialogues": len(s.dialogues),
        "statuses": dict(Counter(r["status"] for r in s.gold.values())),
        "pending_excluded_from_scoring": [
            cid for cid, r in s.gold.items() if r["status"] == "pending"
        ],
    }


def stats(s, panel):
    result = {}
    for tier in v2.TIERS:
        rows = s.select(tier, panel)
        complete = s.select(tier, panel, True)
        result[tier] = {}
        for w in WINDOWS:
            gaps = [len(s.gaps(s.packet(c, w))) for c in rows]
            result[tier][str(w)] = {
                "ready": len(rows),
                "pending": len(complete) - len(rows),
                "annotation_levels": dict(
                    Counter(s.gold[c["id"]]["annotation_level"] for c in rows)
                ),
                "gap_questions": sum(n > 0 for n in gaps),
                "gap_items": sum(gaps),
                "qualification": "仅适合查个案，不适合比较" if sum(gaps) < 30 else None,
            }
    return {"panel": panel, "tiers": result}


def legacy(args):
    require(args.command in {"export", "score", "demo", "stats"}, "unsupported legacy operation")
    require(args.decisions is None, "legacy mode uses the frozen score")
    cases, dialogues = v2.load_suite()
    cases = [c for c in cases if c["tier"] <= v2.TIERS[args.tier]]
    gold = index(lines(V2 / "evaluator/gold.jsonl"))
    if args.command == "export":
        return [v2.replay(c, dialogues) for c in cases]
    if args.command == "demo":
        if args.baseline in ("recent-user-5", "recent-five-users"):
            rows = []
            for c in cases:
                users = [m for m in v2.replay(c, dialogues)["history"] if m["role"] == "user"][-5:]
                left = args.budget
                evidence = []
                for m in users:
                    text = m["text"][: min(400, left)]
                    if text:
                        evidence.append({"source": m["source"], "text": text})
                        left -= len(text)
                rows.append({"id": c["id"], "evidence": evidence})
            return rows
        require(
            args.baseline in ("empty", "last-pair", "lexical", "stale", "oracle"),
            "v2 baseline required",
        )
        return list(v2.demo(cases, dialogues, gold, args.baseline, args.budget))
    if args.command == "score":
        return v2.score(cases, dialogues, gold, lines(args.receipts), args.budget)
    return v2.costs(cases, dialogues)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "command",
        choices=(
            "validate",
            "export",
            "demo",
            "score",
            "stats",
            "compare",
            "review",
            "apply-review",
            "freeze",
        ),
    )
    ap.add_argument("--tier", choices=v2.TIERS, default="quick")
    ap.add_argument("--panel", choices=("dev", "test", "all"), default="dev")
    ap.add_argument("--window", type=int, default=3)
    ap.add_argument("--split", default="gap")
    ap.add_argument("--gap-hours", type=float, default=6)
    ap.add_argument("--budget", type=int, default=2000)
    ap.add_argument("--baseline", choices=NAMES + ("recent-five-users", "stale"), default="empty")
    ap.add_argument("--include-pending", action="store_true", help="export only")
    for key in ("receipts", "decisions", "a", "b", "review-a", "review-b", "out"):
        ap.add_argument("--" + key, type=Path)
    ap.add_argument("--samples", type=int, default=4000)
    ap.add_argument("--seed", type=int, default=20261212)
    args = ap.parse_args()
    policy = split_policy(args.split, args.gap_hours)
    require(args.budget > 0, "positive budget required")
    require(
        not args.include_pending or args.command == "export", "pending cases cannot enter scoring"
    )
    if args.command in ("score", "review", "apply-review"):
        require(args.receipts, "--receipts required")
    if args.window == 99:
        require(policy == "none", "legacy window 99 requires split none")
        result = legacy(args)
    else:
        require(args.window in WINDOWS, "window must be 0,1,3,5")
        s = Suite(policy)
        cases = s.select(args.tier, args.panel, args.include_pending)
        if args.command == "validate":
            result = validate(s)
        elif args.command == "freeze":
            validate(s, False)
            (ROOT / "SHA256SUMS").write_text(
                "".join(f"{h}  {name}\n" for name, h in manifest(ROOT).items()), encoding="utf-8"
            )
            return
        elif args.command == "export":
            result = [s.packet(c, args.window) for c in cases]
        elif args.command == "stats":
            result = stats(s, args.panel)
        elif args.command == "demo":
            name = "recent-user-5" if args.baseline == "recent-five-users" else args.baseline
            result = list(baseline(s, cases, args.window, name, args.budget))
        elif args.command == "compare":
            require(args.a and args.b, "--a and --b are required")
            a, b = [
                score(s, cases, args.window, lines(p), args.budget, lines(d) if d else [])
                for p, d in [(args.a, args.review_a), (args.b, args.review_b)]
            ]
            result = {
                k: compare(a, b, args.samples, args.seed, k)
                for k in ("automatic", "with_human_review")
            }
        else:
            receipts = lines(args.receipts)
            require(
                args.command != "apply-review" or args.decisions,
                "apply-review requires --decisions",
            )
            result = score(
                s,
                cases,
                args.window,
                receipts,
                args.budget,
                lines(args.decisions) if args.decisions else [],
            )
            result["pending_excluded"] = [
                c["id"]
                for c in s.select(args.tier, args.panel, True)
                if s.gold[c["id"]]["status"] == "pending"
            ]
            if args.command == "review":
                result = list(review_packet(s, result["items"], receipts, args.window))
    if isinstance(result, list):
        write_lines(args.out, result)
    elif args.out:
        write(args.out, result)
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError) as exc:
        sys.exit(str(exc))
