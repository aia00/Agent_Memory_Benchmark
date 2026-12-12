import tempfile
import unittest
from pathlib import Path

from annotate import merge, packets
from baselines import baseline
from compare import compare
from grading import assess, apply_decisions, score
from suite import EVAL, V2, Suite, WINDOWS, index, read, segments, v2


class PublicLongV3(unittest.TestCase):
    def test_threshold_is_strict_and_unanswered_final_user_cannot_set_a_date(self):
        msgs = []
        for n, t in enumerate(
            ("2024-01-01T17:00:00Z", "2024-01-01T23:00:00Z", "2024-01-02T05:00:01Z"), 1
        ):
            msgs.extend([{"role": "user"}, {"role": "assistant", "observed_utc": t}])
        msgs.append({"role": "user"})
        for rule, ends in (("none", [4]), ("utc-day", [2, 4]), ("gap:6", [2, 4])):
            rows = segments([], {"w01": msgs}, rule)["w01"]["sessions"]
            self.assertEqual([r["last_round"] for r in rows], ends)

    @classmethod
    def setUpClass(cls):
        cls.s = Suite()
        cls.cases = cls.s.select("full", "dev")

    def test_exact_window_and_append_only_sessions(self):
        for rule in ("utc-day", "none", "gap:6"):
            s = Suite(rule)
            for w in WINDOWS:
                past = {}
                for c in sorted(s.cases, key=lambda x: (x["group"], x["turn"])):
                    p = s.packet(c, w)
                    assigned = [
                        (seg["session"], m["source"])
                        for seg in p["prior_sessions"]
                        for m in seg["messages"]
                    ]
                    old = past.get(c["group"], [])
                    self.assertEqual(assigned[: len(old)], old)
                    self.assertNotIn(p["current_session"], {k for k, _ in assigned})
                    self.assertEqual(
                        [k for _, k in assigned] + [m["source"] for m in p["visible"]],
                        [m["source"] for m in p["history"]],
                    )
                    past[c["group"]] = assigned

    def test_pending_and_leakage(self):
        queue = read(EVAL / "annotation-queue.json")
        packet = list(packets(self.s, queue))[0]
        self.assertEqual(len(queue), 16)
        self.assertNotIn("focus", packet)
        with self.assertRaises(ValueError):
            assess(
                self.s,
                self.s.packet(self.s.by_id[queue[0]], 3),
                {"id": queue[0], "evidence": []},
                2000,
            )
        case = self.cases[0]
        p = self.s.packet(case, 1)
        m = p["visible"][0]
        with self.assertRaises(ValueError):
            assess(
                self.s,
                p,
                {"id": case["id"], "evidence": [{"source": m["source"], "text": m["text"]}]},
                2000,
            )

    def test_oracle_empty_and_review_binding(self):
        for w in WINDOWS:
            empty = list(baseline(self.s, self.cases, w, "empty", 2000))
            oracle = list(baseline(self.s, self.cases, w, "oracle", 2000))
            reports = [score(self.s, self.cases, w, x, 2000) for x in [empty, oracle]]
            self.assertEqual(
                [s["metrics"]["automatic"]["gap_fill"]["rate"] for s in reports], [0, 1]
            )
            paired = compare(*reports, samples=50)
            self.assertEqual(len(paired["improved"]), paired["eligible_questions"])
        c = self.s.by_id["w10-u25"]
        p = self.s.packet(c, 3)
        row = assess(
            self.s,
            p,
            {"id": c["id"], "evidence": [], "raw": "nonliteral", "unmapped_chars": 10},
            2000,
        )
        decision = {
            "id": c["id"],
            "item": "r1",
            "review_key": row["review_key"],
            "verdict": "equivalent",
            "reason": "test fixture",
            "reviewer": "reviewer",
        }
        apply_decisions([row], [decision])
        self.assertEqual((row["automatic"], row["with_human_review"]), ([], ["r1"]))
        with self.assertRaises(ValueError):
            apply_decisions([row], [decision])

    def test_legacy_baselines_all_published_tiers(self):
        from argparse import Namespace
        from bench import legacy

        audit = read(V2.parents[1] / "audit/results.json")
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "r.jsonl"
            for tier in v2.TIERS:
                for name in ("empty", "last-pair", "lexical", "recent-five-users", "oracle"):
                    args = Namespace(
                        command="demo",
                        decisions=None,
                        tier=tier,
                        baseline=name,
                        budget=2000,
                        receipts=path,
                    )
                    v2.write_lines(legacy(args), path)
                    args.command = "score"
                    actual = legacy(args)
                    expected = audit["tiers"][tier]["policies"][name]
                    self.assertEqual({k: actual[k] for k in expected}, expected)

    def test_pending_merge_and_budget(self):
        s = Suite()
        cid = "w01-u25"
        fields = {
            k: s.gold[cid][k] for k in ("required", "background", "superseded", "evidence_missing")
        }
        human = {"id": cid, **fields, "completed_by": "review-a", "window_paraphrase_check": []}
        second = {
            **human,
            "completed_by": "review-b",
            "required": [{**human["required"][0], "answer": "fixture change"}],
        }
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            merge(s, [human], [second], [], out)
            self.assertEqual(index(v2.read_lines(out / "gold-v3.jsonl"))[cid]["status"], "pending")
        c = self.cases[0]
        with self.assertRaises(ValueError):
            assess(
                self.s,
                self.s.packet(c, 0),
                {"id": c["id"], "evidence": [], "raw": "x" * 2001},
                2000,
            )
