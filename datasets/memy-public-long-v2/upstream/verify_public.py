"""Optional online verification against public HF rows. No authentication or writes."""
from concurrent.futures import ThreadPoolExecutor
import json
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from build_inputs import DATASET, REVISION, ROOT, digest, prepared_text


def verify(entry):
    group, ref = entry
    params = dict(dataset=DATASET,config="default",split="train",offset=ref["row"],length=1)
    url="https://datasets-server.huggingface.co/rows?"+urlencode(params)
    req=Request(url,headers={"User-Agent":"Memy-public-benchmark/2"})
    with urlopen(req,timeout=60) as response:
        revision=response.headers.get("x-revision")
        data=json.load(response)
    if revision != REVISION:
        raise ValueError(f"{group}: public viewer serves {revision}; this benchmark uses {REVISION}")
    item,=data["rows"]
    row=item["row"]
    if item["row_idx"]!=ref["row"] or row["conversation_hash"]!=ref["conversation_hash"] or item.get("truncated_cells"):
        raise ValueError(f"{group}: wrong or truncated row")
    for i,msg in enumerate(row["conversation"][:len(ref["content_hashes"])]):
        number=i//2+1
        sid=("U" if i%2==0 else "A")+str(number)
        released=prepared_text(group,number,msg["role"],msg["content"])
        if dict(original=digest(msg["content"]),released=digest(released)) != ref["content_hashes"][sid]:
            raise ValueError(f"{group}:{sid}: source content mismatch")
    for c in CHECKS:
        if c["group"]==group:
            n=c["turn"]
            before,query,after=row["conversation"][2*n-3:2*n]
            if query["role"]!="user" or query["timestamp"] is not None or before["timestamp"]!=c["previous_reply_utc"] or after["timestamp"]!=c["next_reply_utc"]:
                raise ValueError(f"{c['id']}: public time bounds or user position mismatch")
    return {"group":group,"row":ref["row"],"verified_messages":len(ref["content_hashes"])}


if __name__=="__main__":
    CHECKS=json.loads((ROOT/"evaluator/checkpoints.json").read_text())
    refs=json.loads((ROOT/"evaluator/provenance.json").read_text())
    with ThreadPoolExecutor(max_workers=3) as pool:
        print(json.dumps({"revision":REVISION,"groups":list(pool.map(verify,refs.items()))},indent=2))
