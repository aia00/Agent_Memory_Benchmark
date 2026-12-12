"""Rebuild public prefixes from a WildChat row cache. No target assistant answer is released."""
import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REVISION = "f12f35c1a0a6084770f68fa40a6167d36b1984e1"
DATASET = "allenai/WildChat-1M"
PROVENANCE = json.loads((ROOT / "evaluator/provenance.json").read_text(encoding="utf-8"))
REDACTIONS = json.loads((ROOT / "upstream/redactions.json").read_text(encoding="utf-8"))


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def dump(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def prepared_text(group, number, role, raw):
    """Apply [start, end, replacement] edits indexed into the pinned original message."""
    sid = ("U" if role == "user" else "A") + str(number)
    hashes = PROVENANCE[group]["content_hashes"][sid]
    if digest(raw) != hashes["original"]:
        raise ValueError(f"{group}:{sid}: source text does not match the pinned release")
    chunks = []
    cursor = 0
    for start, end, replacement in REDACTIONS.get(group, {}).get(sid, []):
        if not cursor <= start <= end <= len(raw):
            raise ValueError(f"{group}:{sid}: invalid redaction span")
        chunks.extend([raw[cursor:start], replacement])
        cursor = end
    chunks.append(raw[cursor:])
    result = "".join(chunks)
    if digest(result) != hashes["released"]:
        raise ValueError(f"{group}:{sid}: released text checksum mismatch")
    return result


def gather(cache, blind=None):
    design = json.loads((ROOT / "evaluator/design.json").read_text())
    cases, provenance, all_turns = [], {}, []
    for gid, group in design.items():
        row = cache[str(group["row"])]
        assert row["row_idx"] == group["row"] and not row["toxic"] and not row["redacted"] and not row["truncated"]
        msgs = row["messages"]
        assert len(msgs) == 2 * row["turn"]
        assert all(m["role"] == ("assistant" if i % 2 else "user") for i, m in enumerate(msgs))
        times = [m["timestamp"] for m in msgs[1::2]]
        assert all(datetime.fromisoformat(a.replace("Z", "+00:00")) <= datetime.fromisoformat(b.replace("Z", "+00:00")) for a,b in zip(times, times[1:]))
        last = max(c["turn"] for c in group["checks"])
        turns, checksums = [], {}
        for i,msg in enumerate(msgs[:2 * last - 1]):
            n, role = i // 2 + 1, msg["role"]
            assert not msg["redacted"] and not msg["toxic"] and (msg["timestamp"] is None) == (role == "user")
            sid = ("U" if role == "user" else "A") + str(n)
            raw = msg["content"]
            value = prepared_text(gid,n,role,raw)
            checksums[sid] = {"original":digest(raw),"released":digest(value)}
            turns.append(dict(id=sid, role=role, text=value, observed_utc=msg["timestamp"]))
        all_turns.append(dict(group=gid,messages=turns))
        provenance[gid] = dict(dataset=DATASET, revision=REVISION, split="train", row=row["row_idx"],
                               conversation_hash=row["conversation_hash"],language=row["language"],original_turns=row["turn"],
                               viewer=f"https://huggingface.co/datasets/{DATASET}/viewer/default/train?row={group['row']}",
                               content_hashes=checksums)
        for item in group["checks"]:
            n=item["turn"]
            cid=f"{gid}-u{n:02}"
            cases.append(dict(id=cid, group=gid, turn=n, tier=item["tier"], focus=item["focus"],
                              previous_reply_utc=times[n-2],next_reply_utc=times[n-1]))
            if blind:
                dump(blind / f"{cid}.json",dict(id=cid,history=turns[:2*n-2],query=turns[2*n-2],focus=item["focus"]))
    dump(ROOT / "evaluator/checkpoints.json",cases)
    dump(ROOT / "evaluator/provenance.json",provenance)
    with (ROOT / "inputs/dialogues.jsonl").open("w",encoding="utf-8") as f:
        for record in all_turns:
            print(json.dumps(record,ensure_ascii=False),file=f)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("cache",type=Path,help="JSON object keyed by public row_idx, fields as in provenance and source messages")
    p.add_argument("--blind",type=Path,help="optional directory for one independent panel of as-of annotation packets")
    args=p.parse_args()
    if args.blind:
        args.blind.mkdir(exist_ok=True,parents=True)
    gather(json.loads(args.cache.read_text()),args.blind)
