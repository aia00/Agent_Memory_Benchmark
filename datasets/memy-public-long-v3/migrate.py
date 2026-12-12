"""Deterministic one-item migration, with no new semantic annotations."""

import argparse
from pathlib import Path

from suite import EVAL, V2, index, lines, read, require, v2, write, write_lines


def migrate(dest):
    cases, dialogues = v2.load_suite()
    frozen = index(lines(V2 / "evaluator/gold.jsonl"))
    versions = read(V2 / "evaluator/version-checks.json")
    queue = {cid for cid, row in frozen.items() if row["decision"] == "current"}
    queue.update(
        t["case"]
        for t in read(V2 / "evaluator/trajectories.json")
        if t["kind"] == "same_task_later_day"
    )
    queue.add("w12-u19")
    rows = []
    for case in cases:
        cid = case["id"]
        ref = frozen[cid]
        item = {
            "item": "r1",
            "kind": "fact",
            "answer": ref["answer"],
            "sources_any_of": ref["sources_any_of"],
        }
        missing = ref["decision"] == "unknown"
        rows.append(
            {
                "id": cid,
                "status": "pending" if cid in queue else "ready",
                "annotation_level": "awaiting-human" if cid in queue else "v2-single",
                "required": [] if missing else [item],
                "background": [],
                "evidence_missing": [item] if missing else [],
                "superseded": [{"item": "r1", **versions[cid]}] if cid in versions else [],
            }
        )
    holdout = ["w04", "w05", "w09", "w13"]
    dev = sorted(set(dialogues) - set(holdout))
    splits = {
        "dev": dev,
        "test": holdout,
        "quick": [c["id"] for c in cases if c["group"] in dev and c["tier"] == 1],
    }
    write_lines(dest / "gold-v3.jsonl", rows)
    write(dest / "annotation-queue.json", sorted(queue))
    write(dest / "splits.json", splits)
    write(dest / "window-overrides.json", [])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True, help="New or empty evaluator directory")
    args = parser.parse_args()
    require(
        not args.out.exists() or not any(args.out.iterdir()), "choose an empty migration directory"
    )
    migrate(args.out)
