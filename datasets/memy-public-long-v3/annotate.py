"""Prepare blind packets and merge independent human annotations."""
import argparse
from pathlib import Path

from suite import EVAL, WINDOWS, Suite, digest, index, lines, read, require, validate_label, write, write_lines

FIELDS = ("required", "background", "evidence_missing", "superseded")


def packets(s, ids):
    for cid in ids:
        p = s.packet(s.by_id[cid], 3)
        yield {"id": cid, "query": p["query"], "visible": p["visible"],
               "earlier": [m for group in p["prior_sessions"] for m in group["messages"]],
               "template": {"id": cid, **{key: [] for key in FIELDS},
                            "window_paraphrase_check": [], "completed_by": ""},
               "window_paraphrase_check": [{"window": w, "visible_sources": [
                   m["source"] for m in s.packet(s.by_id[cid], w)["visible"]]+[f"{p['group']}:U{p['turn']}"]}
                   for w in WINDOWS]}


def validate_panel(s, row, level):
    require(isinstance(row.get("completed_by"), str) and row["completed_by"].strip(),
            "a completed human panel must name its annotator")
    require(all(isinstance(row.get(k), list) for k in FIELDS + ("window_paraphrase_check",)),
            "incomplete annotation template")
    label = {"id": row["id"], "status": "ready", "annotation_level": level, **{k: row[k] for k in FIELDS}}
    validate_label(label, s.by_id[row["id"]], s.dialogues)
    require(any(label[k] for k in FIELDS[:3]) or row.get("no_required_reason", "").strip(),
            "an empty panel needs an explicit human no-required reason")
    checks = row["window_paraphrase_check"]
    for check in checks:
        require(check["id"] == row["id"], "override case mismatch")
    return label, checks


def merge(s, first, second, resolutions, dest):
    a, b, decisions = index(first), index(second), index(resolutions)
    require(a and a.keys() == b.keys() and decisions.keys() <= a.keys(), "panel ID sets differ")
    require(set(a) <= set(read(EVAL / "annotation-queue.json")), "ID outside the review queue")
    overrides = [r for r in read(EVAL / "window-overrides.json") if r["id"] not in a]
    conflicts = []
    labels = dict(s.gold)
    for cid in sorted(a):
        require(a[cid]["completed_by"].strip() != b[cid]["completed_by"].strip(), "two independent annotators required")
        left = validate_panel(s, a[cid], "double-human")
        right = validate_panel(s, b[cid], "double-human")
        if left == right:
            require(cid not in decisions, "unexpected adjudication for agreement")
            label, checks = left
        else:
            resolved = cid in decisions
            conflicts.append({"id": cid, "status": "adjudicated" if resolved else "pending",
                              "left": a[cid], "right": b[cid]})
            if not resolved:
                labels[cid] = {**labels[cid], "status": "pending", "annotation_level": "awaiting-human"}
                continue
            require(decisions[cid].get("reason", "").strip(), "human adjudication needs a reason")
            label, checks = validate_panel(s, decisions[cid], "adjudicated")
        labels[cid] = label
        overrides.extend(checks)
    s.gold = labels
    s.overrides.clear()
    for r in overrides:
        s.add_override(r)
    write_lines(dest / "gold-v3.jsonl", labels.values())
    write(dest / "window-overrides.json", overrides)
    write(dest / "disagreements.json", conflicts)
    write(dest / "panel-digests.json", {"first": digest(first), "second": digest(second),
                                         "resolutions": digest(resolutions)})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="action", required=True)
    p = commands.add_parser("packet")
    p.add_argument("--ids", nargs="+", help="space- or comma-separated case IDs; default: 16 queued cases")
    p.add_argument("--out", type=Path)
    m = commands.add_parser("merge")
    for key in ("a", "b", "out"):
        m.add_argument("--"+key, type=Path, required=True)
    m.add_argument("--decisions", type=Path)
    args = parser.parse_args()
    suite = Suite()
    if args.action == "packet":
        ids = [cid for arg in args.ids for cid in arg.split(",")] if args.ids else read(EVAL / "annotation-queue.json")
        write_lines(args.out, packets(suite, ids))
    else:
        merge(suite, lines(args.a), lines(args.b), lines(args.decisions) if args.decisions else [], args.out)
