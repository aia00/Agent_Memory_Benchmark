from itertools import product

from suite import carries, require, v2, visible_evidence

NAMES = ("empty", "last-pair", "recent-user-5", "lexical", "oracle")


def oracle(s, p, budget):
    choices = []
    prior = [m for seg in p["prior_sessions"] for m in seg["messages"]]
    shown = visible_evidence(p)
    for item in s.gaps(p):
        alternatives = []
        for bundle in item["sources_any_of"]:
            needed = [
                (p["group"] + ":" + q["id"], q["quote"])
                for q in bundle
                if not carries(q, shown, p["group"])
            ]
            if needed and all(carries(q, prior + shown, p["group"]) for q in bundle):
                alternatives.append(needed)
        require(alternatives, f"{p['id']}:{item['item']}: no deliverable reference for window")
        choices.append(alternatives)

    def packed(combo):
        pairs = list(dict.fromkeys(pair for group in combo for pair in group))
        return [
            (src, text)
            for src, text in pairs
            if not any(s == src and text != t and text in t for s, t in pairs)
        ]

    best = min((packed(c) for c in product(*choices)), key=lambda x: sum(len(t) for _, t in x))
    require(sum(len(t) for _, t in best) <= budget, f"{p['id']}: oracle exceeds budget")
    return [{"source": src, "text": text} for src, text in best]


def baseline(s, cases, window, name, budget):
    for c in cases:
        p = s.packet(c, window)
        prior = [m for seg in p["prior_sessions"] for m in seg["messages"]]
        snippets = []
        if name == "oracle":
            snippets = oracle(s, p, budget)
        elif name == "lexical":
            snippets = v2.lexical_evidence({"query": p["query"], "history": prior}, budget)
        elif name == "last-pair":
            pair = prior[-2:]
            sizes = [min(len(m["text"]), budget // 2) for m in pair]
            for j, msg in enumerate(pair):
                sizes[j] += min(len(msg["text"]) - sizes[j], budget - sum(sizes))
            snippets = [
                {"source": m["source"], "text": m["text"][:n]} for m, n in zip(pair, sizes) if n
            ]
        elif name == "recent-user-5":
            left = budget
            for msg in [m for m in prior if m["role"] == "user"][-5:]:
                excerpt = msg["text"][: min(400, left)]
                if excerpt:
                    snippets.append({"source": msg["source"], "text": excerpt})
                    left -= len(excerpt)
        else:
            require(name == "empty", "unknown baseline")
        yield {"id": c["id"], "window": window, "split": p["split"], "evidence": snippets}
