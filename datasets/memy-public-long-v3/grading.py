"""Score the text delivered by the cutoff against the visible window."""

from collections import Counter
import math

from suite import carries, digest, index, require, supported, visible_evidence

VERDICTS = {"equivalent", "not_equivalent", "contradicts"}


def measure(p, receipt, budget):
    cid = p["id"]
    require(
        receipt["id"] == cid and receipt.get("window", p["window"]) == p["window"],
        f"{cid}: wrong window",
    )
    require(receipt.get("split", p["split"]) == p["split"], f"{cid}: wrong split")
    allowed = {m["source"]: m["text"] for s in p["prior_sessions"] for m in s["messages"]}
    evidence, summary = receipt["evidence"], receipt.get("summary", "")
    require(isinstance(evidence, list) and isinstance(summary, str), f"{cid}: invalid receipt")
    raw = receipt.get("raw")
    require(raw is None or isinstance(raw, str), f"{cid}: invalid raw text")
    spans = []
    for entry in evidence:
        src, text = entry["source"], entry["text"]
        require(
            src in allowed and isinstance(text, str) and text.strip() and text in allowed[src],
            f"{cid}: future, visible, foreign or unsupported quotation {src}",
        )
        if raw is not None:
            start = entry.get("start")
            if start is None:
                start = raw.find(text)
                while start >= 0 and any(start < hi and start + len(text) > lo for lo, hi in spans):
                    start = raw.find(text, start + 1)
            require(
                type(start) is int
                and start >= 0
                and raw[start : start + len(text)] == text
                and all(start >= hi or start + len(text) <= lo for lo, hi in spans),
                f"{cid}: evidence absent from raw",
            )
            spans.append((start, start + len(text)))
    require(raw is None or not summary or summary in raw, f"{cid}: summary absent from raw")
    size = len(raw) if raw is not None else sum(len(e["text"]) for e in evidence) + len(summary)
    require(size <= budget, f"{cid}: delivery exceeds {budget} characters")
    unmapped = size - sum(len(e["text"]) for e in evidence)
    if "unmapped_chars" in receipt:
        require(
            type(receipt["unmapped_chars"]) is int and receipt["unmapped_chars"] == unmapped,
            f"{cid}: unmapped_chars disagrees with delivery",
        )
    for k in ("latency_ms", "ingest_chars"):
        if k in receipt:
            value = receipt[k]
            require(
                type(value) in (int, float)
                and math.isfinite(value)
                and value >= 0
                and (k != "ingest_chars" or type(value) is int),
                f"{cid}: invalid {k}",
            )
    return size, unmapped


def assess(s, p, r, budget):
    ref = s.gold[p["id"]]
    require(ref["status"] == "ready", f"{p['id']}: pending annotations cannot be scored")
    size, unmapped = measure(p, r, budget)
    shown, delivered = visible_evidence(p), r["evidence"]
    gaps = s.gaps(p)
    hits = []
    for item in gaps:
        for bundle in item["sources_any_of"]:
            if any(carries(q, delivered, p["group"]) for q in bundle) and all(
                carries(q, shown + delivered, p["group"]) for q in bundle
            ):
                hits.append(item["item"])
                break
    versions = []
    for rule in ref["superseded"]:
        updated = rule.get("updated")
        if updated is None:
            item = next(i for i in ref["required"] + ref["background"] if i["item"] == rule["item"])
            updated = [q for bundle in item["sources_any_of"] for q in bundle]
        old = any(carries(q, delivered, p["group"]) for q in rule["older"])
        new = any(carries(q, delivered, p["group"]) for q in updated)
        versions.append(
            {
                (False, False): "neither",
                (True, False): "older_only",
                (True, True): "both",
                (False, True): "updated_only",
            }[old, new]
        )
    gap_ids = [i["item"] for i in gaps]
    to_read = [i for i in gap_ids if size and (i not in hits or unmapped or r.get("summary"))]
    return {
        "id": p["id"],
        "group": p["group"],
        "annotation_level": ref["annotation_level"],
        "window_has": [item["item"] for item in ref["required"] if item["item"] not in gap_ids],
        "review_key": digest([p, ref, gap_ids, r, budget]),
        "gaps": gap_ids,
        "automatic": hits,
        "with_human_review": list(hits),
        "needs_reading": to_read,
        "reviewed": {},
        "evidence_missing": [i["item"] for i in ref["evidence_missing"]],
        "quiet_eligible": not gaps and not ref["evidence_missing"],
        "background_items": len(ref["background"]),
        "background_hits": [
            i["item"] for i in ref["background"] if supported(i, delivered, p["group"])
        ],
        "versions": versions,
        "delivered_chars": size,
        "unmapped_chars": unmapped,
        "repeated_chars": sum(
            len(e["text"]) for e in delivered if any(e["text"] in m["text"] for m in shown)
        ),
    }


def apply_decisions(rows, decisions):
    lookup = index(rows)
    seen = set()
    for d in decisions:
        row = lookup[d["id"]]
        item = d["item"]
        key = row["id"], item
        require(
            key not in seen
            and d["review_key"] == row["review_key"]
            and item in row["needs_reading"]
            and d["verdict"] in VERDICTS
            and d.get("reviewer", "").strip()
            and d.get("reason", "").strip(),
            f"invalid or stale review {key}",
        )
        seen.add(key)
        row["reviewed"][item] = d["verdict"]
        row["needs_reading"].remove(item)
        credited = row["with_human_review"]
        if d["verdict"] == "equivalent" and item not in credited:
            credited.append(item)
        elif d["verdict"] != "equivalent" and item in credited:
            credited.remove(item)


def fraction(n, d):
    return {"numerator": n, "denominator": d, "rate": n / d if d else None}


def metrics(rows):
    gaps = [r for r in rows if r["gaps"]]
    quiet = [r for r in rows if r["quiet_eligible"]]
    items = sum(len(r["gaps"]) for r in gaps)
    result = {}
    for key in ("automatic", "with_human_review"):
        result[key] = {
            "gap_fill": fraction(sum(set(r[key]) == set(r["gaps"]) for r in gaps), len(gaps)),
            "item_recall": fraction(sum(len(r[key]) for r in gaps), items),
            "partial": [
                {"id": r["id"], "k": len(r[key]), "m": len(r["gaps"])}
                for r in gaps
                if 0 < len(r[key]) < len(r["gaps"])
            ],
        }
    result.update(
        window_already_has_items=sum(len(r["window_has"]) for r in rows),
        gap_items=items,
        quiet_correct=fraction(sum(r["delivered_chars"] == 0 for r in quiet), len(quiet)),
        no_gap_delivered_chars=sum(r["delivered_chars"] for r in quiet),
        repeated_chars=sum(r["repeated_chars"] for r in rows),
        versions=dict(Counter(v for r in rows for v in r["versions"])),
        background=fraction(
            sum(len(r["background_hits"]) for r in rows), sum(r["background_items"] for r in rows)
        ),
        delivered_chars=sum(r["delivered_chars"] for r in rows),
        unmapped_chars=sum(r["unmapped_chars"] for r in rows),
        outstanding_readings=sum(len(r["needs_reading"]) for r in rows),
        human_decisions=sum(len(r["reviewed"]) for r in rows),
        evidence_missing_items=sum(len(r["evidence_missing"]) for r in rows),
        qualification="仅适合查个案，不适合比较" if items < 30 else None,
    )
    return result


def score(s, cases, window, receipts, budget, decisions=()):
    by_id = index(receipts)
    require(
        by_id.keys() == {c["id"] for c in cases},
        "expected exactly one receipt per ready selected case",
    )
    rows = [assess(s, s.packet(c, window), by_id[c["id"]], budget) for c in cases]
    apply_decisions(rows, decisions)
    levels = sorted({r["annotation_level"] for r in rows})
    return {
        "window": window,
        "questions": len(rows),
        "budget": budget,
        "metrics": metrics(rows),
        "by_annotation_level": {
            k: metrics([r for r in rows if r["annotation_level"] == k]) for k in levels
        },
        "items": rows,
    }


def review_packet(s, rows, receipts, window):
    actual = index(receipts)
    for row in rows:
        cid = row["id"]
        p = s.packet(s.by_id[cid], window)
        items = index(s.gold[cid]["required"], "item")
        for key in row["needs_reading"]:
            yield {
                "id": cid,
                "window": window,
                "item": key,
                "review_key": row["review_key"],
                "query": p["query"],
                "visible": p["visible"],
                "requirement": items[key],
                "receipt": actual[cid],
                "verdict": "",
                "reviewer": "",
                "reason": "",
            }
