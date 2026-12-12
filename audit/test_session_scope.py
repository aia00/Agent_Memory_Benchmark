import unittest

from session_scope import SUITE, bench, check_scope


class SessionScopeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases, cls.dialogues = bench.load_suite()
        cls.refs = bench.indexed(bench.read_lines(SUITE / "evaluator/gold.jsonl"))

    def report(self, mode="utc-day", window=3, receipts=None):
        return check_scope(self.cases, self.dialogues, self.refs, mode, window, receipts)

    def test_native_threads_have_no_eligible_reference_even_with_an_empty_window(self):
        for size, expected_visible in [(0, 0), (3, 19)]:
            result = self.report("thread", size)
            self.assertEqual(result["host_window_exact"], expected_visible)
            self.assertEqual(result["could_add_from_prior_session"], 0)
            self.assertIsNone(result["new_exact_matches_from_receipts"])

    def test_midnight_and_same_day_alternatives(self):
        result = self.report()
        self.assertEqual(result["ambiguous_query_ids"], ["w03-u14", "w12-u28"])
        slots = result["history_by_case"]
        eligible = {cid: row["has_same_session_alternative"] for cid, row in slots.items()
                    if row["status"] == "can_complete_from_prior_session"}
        self.assertEqual(eligible, {"w03-u22": True, "w08-u18": False})
        self.assertIsNone(result["new_exact_matches_from_receipts"])
        ambiguous = self.report(receipts=[{"id": "w03-u14", "evidence": []}])
        self.assertEqual(ambiguous["unscored_receipts_ambiguous_day"], ["w03-u14"])
        self.assertIsNone(ambiguous["new_exact_matches_from_receipts"])
        wide_window = self.report(window=100)["history_by_case"]
        self.assertEqual(wide_window["w03-u22"]["status"], "already_in_window")
        self.assertEqual(wide_window["w08-u18"]["status"], "can_complete_from_prior_session")

    def test_window_and_delivered_excerpt_can_complete_a_bundle_together(self):
        case = bench.indexed(self.cases)["w08-u18"]
        older = self.refs[case["id"]]["sources_any_of"][0][0]
        current = self.dialogues[case["group"]][2 * 17 - 2]
        ref = {"decision": "history", "sources_any_of": [
            [older, {"id": current["id"], "quote": current["text"]}]
        ]}
        receipt = {"id": case["id"],
                   "evidence": [{"source": "w08:U11", "text": older["quote"]}]}
        result = check_scope([case], self.dialogues, {case["id"]: ref}, "utc-day", 3, [receipt])
        self.assertEqual(result["host_window_exact"], 0)
        self.assertEqual(result["new_exact_matches_from_receipts"], 1)

    def test_credits_only_delivered_text_and_keeps_missing_separate(self):
        cid = "w08-u18"
        source = "w08:U11"
        quote = self.refs[cid]["sources_any_of"][0][0]["quote"]
        for items, summary, expected, count in [
            ([], "", "empty", 0),
            ([], "用户把决策间隔调到了最大", "needs_reading", 0),
            ([{"source": source, "text": quote[:4]}], "", "needs_reading", 0),
            ([{"source": source, "text": quote}], "", "new_exact_match", 1),
        ]:
            with self.subTest(expected=expected, count=count):
                result = self.report(receipts=[{"id": cid, "evidence": items, "summary": summary}])
                self.assertEqual(result["eligible_with_receipt"], 1)
                self.assertEqual(result["eligible_missing_receipt"], 1)
                self.assertEqual(result["history_by_case"][cid]["receipt"], expected)
                self.assertEqual(result["new_exact_matches_from_receipts"], count)
                self.assertEqual(result["receipts_with_summary_to_review"], [cid] if summary else [])

    def test_rejects_same_session_foreign_future_and_over_budget_receipts(self):
        quote = self.refs["w03-u22"]["sources_any_of"][0][0]["quote"]
        for cid, evidence, summary in [
            ("w03-u22", [{"source": "w03:U15", "text": quote}], ""),
            ("w08-u18", [{"source": "w03:U1", "text": quote}], ""),
            ("w03-u14", [{"source": "w03:U15", "text": quote}], ""),
            ("w03-u22", [], "a" * 2001),
        ]:
            with self.subTest(cid=cid, evidence=evidence), self.assertRaises(ValueError):
                self.report(receipts=[{"id": cid, "evidence": evidence, "summary": summary}])


if __name__ == "__main__":
    unittest.main()
