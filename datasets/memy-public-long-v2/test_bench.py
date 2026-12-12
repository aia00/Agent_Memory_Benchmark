"""Regression checks for temporal cutoffs and credit for evidence actually delivered."""
import unittest

import bench


class PublicReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases, cls.dialogues = bench.load_suite()
        cls.cases_by_id = bench.indexed(cls.cases)
        cls.refs = bench.indexed(bench.read_lines(bench.ROOT / "evaluator/gold.jsonl"))

    def test_cutoff_at_every_real_query(self):
        for c in self.cases:
            packet = bench.replay(c, self.dialogues)
            self.assertEqual(set(packet), {"id", "query", "history"})
            n, g = c["turn"], c["group"]
            self.assertEqual(packet["query"], self.dialogues[g][2*n-2]["text"])
            self.assertEqual([m["source"] for m in packet["history"]],
                             [f"{g}:{role}{t}" for t in range(1, n) for role in ("U", "A")])

    def result(self, cid, evidence, summary=""):
        c = self.cases_by_id[cid]
        receipt = dict(id=cid, evidence=evidence, summary=summary)
        return bench.coverage(receipt,c,self.dialogues[c["group"]],self.refs[cid],2000)[0]

    def test_future_query_and_other_group_cannot_supply_a_quote(self):
        for source, text in [("w02:U26", "添加一条显示对角线"), ("w02:A26","foo"),
                             ("w03:U1","把我说的中文翻译成日语"), ("w02:U24","R=G=B")]:
            with self.assertRaises(ValueError):
                self.result("w02-u26",[{"source":source,"text":text}])

    def test_both_prior_versions_needed_for_language_comparison(self):
        bundle = [{"source":"w12:U17","text":"Write this in Cantonese:"},
                  {"source":"w12:U18","text":"Write this in Mandarin:"}]
        self.assertEqual(self.result("w12-u19",bundle),"cited_hit")
        self.assertEqual(self.result("w12-u19",bundle[:1]),"needs_reading")

    def test_equivalent_original_instructions(self):
        for source in ("w03:U1","w03:U15"):
            self.assertEqual(self.result("w03-u22",[{"source":source,"text":"把我说的中文翻译成日语"}]),"cited_hit")

    def test_repetition_and_unverified_summaries(self):
        self.assertEqual(self.result("w12-u27",[{"source":"w12:U26","text":"Abrasive blast 60m2"}]),"delivered")
        self.assertEqual(self.result("w02-u26",[],"RGB 三个分量相等"),"needs_reading")
        self.assertEqual(self.result("w08-u17",[]),"quiet")
        with self.assertRaises(ValueError):
            self.result("w08-u17",[],"a"*2001)

    def test_full_tier_receipts_and_stale_controls(self):
        bad = list(bench.demo(self.cases,self.dialogues,self.refs,"empty",2000))
        for incomplete in (bad[:-1],bad+[bad[0]]):
            with self.assertRaises(ValueError):
                bench.score(self.cases,self.dialogues,self.refs,incomplete,2000)
        stale = list(bench.demo(self.cases,self.dialogues,self.refs,"stale",2000))
        self.assertEqual(bench.score(self.cases,self.dialogues,self.refs,stale,2000)["version_in_excerpts"],{"older_only":4})


if __name__=="__main__":
    unittest.main()
