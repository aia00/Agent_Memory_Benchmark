"""Read pinned WildChat filter-page caches and emit metadata for human screening."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
V2 = ROOT.parent / "memy-public-long-v2"
CHANGE = re.compile(
    r"改[为成用回]|改一下|换[成为回]|撤[回销]|取消|不要.{0,12}(?:了|改用)|"
    r"\b(?:instead(?: of)?|revert|undo|withdraw|scratch that|cancel|"
    r"change (?:it|that|the .{1,24}?) to|switch (?:it |back )?to|"
    r"actually.{0,18}(?:use|make|change))\b",
    re.I,
)


def candidates(pages):
    spec = json.loads((V2 / "upstream/sampling.json").read_text())
    thresholds = {r["language"]: r["minimum_turns"] for r in spec["filters"].values()}
    original = json.loads((V2 / "evaluator/provenance.json").read_text())
    seen = {r["conversation_hash"] for r in original.values()}
    for path in sorted(pages):
        page = json.loads(path.read_text(encoding="utf-8"))
        if page["revision"] != spec["revision"]:
            raise ValueError(f"wrong source revision in {path.name}")
        for row in page["rows"]:
            lang = row["language"]
            if (
                row["conversation_hash"] in seen
                or lang not in thresholds
                or row["turn"] < thresholds[lang]
                or row["truncated"]
                or row["toxic"]
                or row["redacted"]
            ):
                continue
            msgs = row["messages"]
            if len(msgs) != 2 * row["turn"] or any(
                m["role"] != ("assistant" if i % 2 else "user")
                or m.get("toxic")
                or m.get("redacted")
                for i, m in enumerate(msgs)
            ):
                continue
            times = [
                datetime.fromisoformat(m["timestamp"].replace("Z", "+00:00")).astimezone(
                    timezone.utc
                )
                for m in msgs[1::2]
                if m.get("timestamp")
            ]
            if len(times) != row["turn"] or times != sorted(times):
                continue
            dates = sorted({t.date().isoformat() for t in times})
            edits = [
                i // 2 + 1
                for i, m in enumerate(msgs)
                if m["role"] == "user" and CHANGE.search(m["content"])
            ]
            if len(dates) >= 2 and edits:
                seen.add(row["conversation_hash"])
                yield {
                    "row": row["row_idx"],
                    "conversation_hash": row["conversation_hash"],
                    "revision": spec["revision"],
                    "language": lang,
                    "rounds": row["turn"],
                    "utc_dates": len(dates),
                    "first_utc_day": dates[0],
                    "last_utc_day": dates[-1],
                    "change_word_rounds": edits,
                    "status": "candidate",
                }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pages", nargs="+", type=Path)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    rows = sorted(candidates(args.pages), key=lambda r: r["row"])
    args.out.write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8"
    )
