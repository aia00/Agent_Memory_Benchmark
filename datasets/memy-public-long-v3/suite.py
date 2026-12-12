"""Frozen inputs, session construction and label validation (Python 3.9+)."""

import hashlib
import importlib.util
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent
V2 = ROOT.parent / "memy-public-long-v2"
EVAL = ROOT / "evaluator"
spec = importlib.util.spec_from_file_location("public_long_frozen_v2", V2 / "bench.py")
v2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v2)
read = v2.read_json
lines = v2.read_lines
require = v2.require
index = v2.indexed
WINDOWS = (0, 1, 3, 5)
KINDS = {"fact", "constraint", "material", "decision", "assistant_claim"}


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_lines(path, rows):
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
    v2.write_lines(rows, path)


def digest(value):
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def split_policy(value, hours=6):
    if value in ("none", "utc-day"):
        return value
    name, sep, arg = value.partition(":")
    require(name == "gap", "split must be none, utc-day or gap[:hours]")
    n = float(arg if sep else hours)
    require(math.isfinite(n) and n > 0, "gap hours must be positive")
    return "gap:" + format(n, ".15g")


def segments(cases, dialogues, policy):
    result = {}
    for gid, messages in dialogues.items():
        turns = (len(messages) + 1) // 2
        times = [v2.stamp(m["observed_utc"]) for m in messages if m["role"] == "assistant"]
        sessions = []
        for k, now in enumerate(times, 1):
            cut = k == 1
            if k > 1:
                before = times[k - 2]
                if policy == "utc-day":
                    cut = now.date() != before.date()
                elif policy.startswith("gap:"):
                    cut = (now - before).total_seconds() > float(policy[4:]) * 3600
            if cut:
                sessions.append(
                    {
                        "session": f"{gid}:s{len(sessions) + 1}",
                        "first_round": k,
                        "session_date": now.date().isoformat(),
                    }
                )
            sessions[-1]["last_round"] = k
        sessions[-1]["last_round"] = turns
        result[gid] = {"policy": policy, "sessions": sessions}
    return result


def packet(case, dialogues, schedule, window):
    p = v2.replay(case, dialogues)
    g, n = case["group"], case["turn"]
    first = max(1, n - window)
    prior = []
    for seg in schedule[g]["sessions"]:
        start, end = seg["first_round"], seg["last_round"]
        if start < first:
            msgs = p["history"][2 * (start - 1) : 2 * min(end, first - 1)]
            prior.append(
                {"session": seg["session"], "session_date": seg["session_date"], "messages": msgs}
            )
        if start <= n <= end:
            current = seg["session"] if start >= first else f"{seg['session']}@{first}"
            break
    p.update(
        group=g,
        turn=n,
        window=window,
        split=schedule[g]["policy"],
        visible=p["history"][2 * (first - 1) :],
        prior_sessions=prior,
        current_session=current,
        session_start=(n == first or n == start),
        cutoff_utc=case["previous_reply_utc"],
    )
    return p


def messages_allowed(case, dialogues):
    return {m["id"]: m["text"] for m in dialogues[case["group"]][: 2 * case["turn"] - 1]}


def validate_label(row, case, dialogues):
    cid = case["id"]
    require(row["id"] == cid and row["status"] in {"ready", "pending"}, f"{cid}: status")
    require(
        row["annotation_level"] in {"v2-single", "awaiting-human", "double-human", "adjudicated"},
        f"{cid}: annotation level",
    )
    require(
        (row["status"] == "pending") == (row["annotation_level"] == "awaiting-human"),
        f"{cid}: inconsistent status",
    )
    allowed = messages_allowed(case, dialogues)
    items = row["required"] + row["background"] + row["evidence_missing"]
    require(len({i["item"] for i in items}) == len(items), f"{cid}: duplicate item")
    for group in ("required", "background", "evidence_missing"):
        require(isinstance(row[group], list), f"{cid}: invalid {group}")
        for i in row[group]:
            require(
                isinstance(i["item"], str)
                and i["item"].strip()
                and i["kind"] in KINDS
                and isinstance(i["answer"], str)
                and i["answer"].strip(),
                f"{cid}: invalid item",
            )
            require(
                isinstance(i["sources_any_of"], list)
                and (group == "evidence_missing" or i["sources_any_of"]),
                f"{cid}: missing sources",
            )
            for bundle in i["sources_any_of"]:
                require(isinstance(bundle, list) and bundle, f"{cid}: empty alternative")
                for q in bundle:
                    v2.check_quote(q, allowed, cid)
    for old in row["superseded"]:
        require(
            old["item"] in {i["item"] for i in row["required"] + row["background"]}
            and old["older"],
            f"{cid}: superseded item",
        )
        for q in old["older"] + old.get("updated", []):
            v2.check_quote(q, allowed, cid)


def visible_evidence(p):
    return p["visible"] + [{"source": f"{p['group']}:U{p['turn']}", "text": p["query"]}]


def carries(quote, passages, group):
    return any(
        m["source"] == group + ":" + quote["id"] and quote["quote"] in m["text"] for m in passages
    )


def supported(item, passages, group):
    return any(
        all(carries(q, passages, group) for q in bundle) for bundle in item["sources_any_of"]
    )


class Suite:
    def __init__(self, policy="gap:6"):
        self.cases, self.dialogues = v2.load_suite()
        self.by_id = index(self.cases)
        self.schedule = segments(self.cases, self.dialogues, policy)
        self.gold = index(lines(EVAL / "gold-v3.jsonl"))
        self.splits = read(EVAL / "splits.json")
        self.overrides = {}
        for r in read(EVAL / "window-overrides.json"):
            self.add_override(r)

    def add_override(self, r):
        key = r["id"], r["window"], r["item"]
        require(
            key not in self.overrides
            and r["window"] in WINDOWS
            and type(r["visible"]) is bool
            and r["reason"].strip(),
            f"invalid window override {key}",
        )
        case = self.by_id[r["id"]]
        require(
            r["item"] in {i["item"] for i in self.gold[r["id"]]["required"]},
            "unknown override item",
        )
        if r["visible"]:
            p = self.packet(case, r["window"])
            require(
                r["evidence"]
                and all(carries(q, visible_evidence(p), case["group"]) for q in r["evidence"]),
                f"{key}: override needs window evidence",
            )
        self.overrides[key] = r["visible"]

    def packet(self, case, window):
        return packet(case, self.dialogues, self.schedule, window)

    def gaps(self, p):
        return [
            i
            for i in self.gold[p["id"]]["required"]
            if not self.overrides.get(
                (p["id"], p["window"], i["item"]), supported(i, visible_evidence(p), p["group"])
            )
        ]

    def select(self, tier, panel="dev", include_pending=False):
        groups = set(self.dialogues if panel == "all" else self.splits[panel])
        return [
            c
            for c in self.cases
            if c["group"] in groups
            and (
                c["id"] in self.splits["quick"] if tier == "quick" else c["tier"] <= v2.TIERS[tier]
            )
            and (include_pending or self.gold[c["id"]]["status"] == "ready")
        ]
