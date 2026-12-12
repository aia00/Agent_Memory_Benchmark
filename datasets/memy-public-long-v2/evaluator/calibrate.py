"""Recompute all zero-API baselines and coverage counts."""
from collections import Counter
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import bench


def write(file,obj):
    (ROOT/"evaluator"/file).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


def run():
    cases,dialogs=bench.load_suite()
    refs=bench.indexed(bench.read_lines(ROOT/"evaluator/gold.jsonl"))
    design=bench.read_json(ROOT/"evaluator/design.json")
    prov=bench.read_json(ROOT/"evaluator/provenance.json")
    traces=bench.read_json(ROOT/"evaluator/trajectories.json")
    same={t["case"] for t in traces if t["kind"]=="same_task_later_day"}
    edits={t["case"] for t in traces if t["kind"]=="repeated_edit"}
    distance=Counter()
    for c in cases:
        ref=refs[c["id"]]
        if ref["decision"]=="history":
            age=min(max(c["turn"]-int(q["id"][1:]) for q in bundle) for bundle in ref["sources_any_of"])
            distance["1" if age==1 else "2–5" if age<=5 else "6–15" if age<=15 else "16+"] += 1
    coverage=dict(chats=len(dialogs),questions=len(cases),languages=Counter(v["language"] for v in prov.values()),
                  domains_by_question=Counter(design[c["group"]]["domain"] for c in cases),
                  classes=Counter(x["decision"] for x in refs.values()),nearest_reference_age=distance,
                  verified_same_task_later_day=sorted(same),verified_repeated_edits=sorted(edits),
                  both_at_same_checkpoint=sorted(same & edits))
    result={}
    for tier_name,tier in bench.TIERS.items():
        subset=[c for c in cases if c["tier"]<=tier]
        baselines={}
        for name in ("empty","last-pair","lexical","stale","oracle"):
            receipts=list(bench.demo(subset,dialogs,refs,name,2000))
            summary=bench.score(subset,dialogs,refs,receipts,2000)
            baselines[name]={k:v for k,v in summary.items() if k!="items"}
        result[tier_name]={"input":bench.costs(subset,dialogs),"baselines":baselines}
    write("coverage.json",coverage)
    write("calibration.json",result)


if __name__=="__main__":
    run()
