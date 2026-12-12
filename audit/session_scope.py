"""Check which frozen references a prompt could receive after excluding its session."""
import argparse
from collections import Counter
import json
from pathlib import Path

from evaluate import BUDGET, SUITE, bench, frozen_bundle_visible


def partition(case, history, mode):
    """Keep each completed user/assistant round together. Never read the target reply."""
    if mode == "thread":
        return [], history
    if mode != "utc-day":
        raise ValueError(f"unknown session rule: {mode}")
    day = case["previous_reply_utc"][:10]
    # Evaluator metadata bounds the query time. If it straddles midnight,
    # neither side is a defensible current session for this checkpoint.
    if day != case["next_reply_utc"][:10]:
        return None
    earlier, current = [], []
    for i in range(0, len(history), 2):
        user, reply = history[i:i + 2]
        destination = earlier if reply["observed_utc"][:10] < day else current
        destination.extend((user, reply))
    return earlier, current


def check_scope(cases, dialogues, refs, mode, window_rounds=3, receipts=None):
    if window_rounds < 0:
        raise ValueError("window rounds must be nonnegative")
    supplied = {} if receipts is None else bench.indexed(receipts)
    bench.require(not (supplied.keys() - {c["id"] for c in cases}), "unknown receipt ID")
    slots = {}
    ambiguous = []
    unscored_receipts = []
    pending_review = []
    for case in cases:
        cid = case["id"]
        ref = refs[cid]
        receipt = supplied.get(cid)
        history = bench.replay(case, dialogues)["history"]
        parts = partition(case, history, mode)
        if receipt is not None:
            # Validate cutoff, attribution, excerpts and budget even on non-history cases.
            _, chars = bench.coverage(receipt, case, dialogues[case["group"]], ref, BUDGET)
        if parts is None:
            ambiguous.append(cid)
            if receipt is not None:
                unscored_receipts.append(cid)
            if ref["decision"] == "history":
                slots[cid] = {"status": "ambiguous_query_day"}
            continue
        if receipt is not None:
            eligible_ids = {m["source"] for m in parts[0]}
            for excerpt in receipt["evidence"]:
                bench.require(excerpt["source"] in eligible_ids,
                              f"{cid}: cited source belongs to the excluded session")
            if receipt.get("summary"):
                pending_review.append(cid)
        if ref["decision"] != "history":
            continue
        earlier, current = parts
        window = current[-2 * window_rounds:] if window_rounds else []
        if frozen_bundle_visible(case, ref, window):
            status = "already_in_window"
        elif frozen_bundle_visible(case, ref, window + earlier):
            status = "can_complete_from_prior_session"
        else:
            status = "blocked_by_session_exclusion"
        row = {"status": status}
        slots[cid] = row
        if status != "can_complete_from_prior_session":
            continue
        row["has_same_session_alternative"] = frozen_bundle_visible(case, ref, current)
        if receipt is None:
            row["receipt"] = "missing"
        elif frozen_bundle_visible(case, ref, window + receipt["evidence"]):
            row["receipt"] = "new_exact_match"
        else:
            row["receipt"] = "needs_reading" if chars else "empty"

    counts = Counter(row["status"] for row in slots.values())
    deliveries = Counter(row["receipt"] for row in slots.values() if "receipt" in row)
    observed = sum(deliveries.values()) - deliveries["missing"]
    return {
        "mode": mode,
        "current_session_window_rounds": window_rounds,
        "queries": len(cases),
        "history_slots": len(slots),
        "host_window_exact": counts["already_in_window"],
        "could_add_from_prior_session": counts["can_complete_from_prior_session"],
        "blocked_by_session_exclusion": counts["blocked_by_session_exclusion"],
        "ambiguous_history_slots": counts["ambiguous_query_day"],
        "ambiguous_query_ids": ambiguous,
        "supplied_receipts": len(supplied),
        "unscored_receipts_ambiguous_day": unscored_receipts,
        "eligible_with_receipt": observed,
        "eligible_missing_receipt": deliveries["missing"],
        "new_exact_matches_from_receipts": deliveries["new_exact_match"] if observed else None,
        "eligible_receipts_needing_reading": deliveries["needs_reading"],
        "receipts_with_summary_to_review": pending_review,
        "history_by_case": slots,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("thread", "utc-day"))
    parser.add_argument("--window-rounds", type=int, default=3)
    parser.add_argument("--receipts", type=Path,
                        help="Actual delivered excerpts/summary in bench.py JSONL format")
    args = parser.parse_args()
    if args.receipts and not args.mode:
        parser.error("--receipts requires the --mode used to produce them")
    if args.window_rounds < 0:
        parser.error("--window-rounds must be nonnegative")
    bench.validate()
    cases, dialogues = bench.load_suite()
    refs = bench.indexed(bench.read_lines(SUITE / "evaluator/gold.jsonl"))
    receipts = bench.read_lines(args.receipts) if args.receipts else None
    modes = [args.mode] if args.mode else ["thread", "utc-day"]
    reports = [check_scope(cases, dialogues, refs, mode, args.window_rounds, receipts)
               for mode in modes]
    print(json.dumps(reports, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
