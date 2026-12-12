from collections import defaultdict
import random

from suite import index, require


def compare(a, b, samples=4000, seed=20261212, column="automatic"):
    left, right = index(a["items"]), index(b["items"])
    require(
        left.keys() == right.keys() and a["window"] == b["window"] and samples > 0, "unpaired runs"
    )
    pairs = {"improved": [], "regressed": [], "both_correct": [], "both_incorrect": []}
    by_group = defaultdict(lambda: [0, 0])
    for cid, row in left.items():
        d = by_group[row["group"]]
        other = right[cid]
        require(row["gaps"] == other["gaps"], "unequal gap sets")
        if not row["gaps"]:
            continue
        x, y = (set(r[column]) == set(r["gaps"]) for r in (row, other))
        pair = {
            (False, True): "improved",
            (True, False): "regressed",
            (True, True): "both_correct",
            (False, False): "both_incorrect",
        }[x, y]
        pairs[pair].append(cid)
        d[0] += int(y) - int(x)
        d[1] += 1
    clusters = list(by_group.values())
    total = sum(n for _, n in clusters)
    draws = []
    rng = random.Random(seed)
    if sum(n > 0 for _, n in clusters) >= 2:
        for _ in range(samples):
            sample = rng.choices(clusters, k=len(clusters))
            denominator = sum(n for _, n in sample)
            if denominator:
                draws.append(sum(delta for delta, _ in sample) / denominator)
    draws.sort()
    return {
        **pairs,
        "direction": "B minus A",
        "column": column,
        "eligible_questions": total,
        "clusters": sorted(by_group),
        "seed": seed,
        "requested_draws": samples,
        "valid_draws": len(draws),
        "difference": sum(d for d, _ in clusters) / total if total else None,
        "ci95": [draws[int((len(draws) - 1) * q)] for q in (0.025, 0.975)] if draws else None,
        "qualification": a["metrics"]["qualification"],
    }
