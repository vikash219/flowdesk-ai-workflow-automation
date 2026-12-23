"""Evaluate frozen synthetic scenario labels, not field data; no tuning on these results."""
import json, time, statistics
from pathlib import Path
from engine import qualify

ROOT=Path(__file__).parent
cases=json.loads((ROOT/"benchmarks/cases.json").read_text())
labels=["qualified","review","nurture","discard"]
matrix={actual:{pred:0 for pred in labels} for actual in labels}; rows=[];times=[]
for i,(gold,text) in enumerate(cases):
    t=time.perf_counter();res=qualify(text);times.append((time.perf_counter()-t)*1000)
    matrix[gold][res.route]+=1
    rows.append({"case":i+1,"expected":gold,"predicted":res.route,"evidence":res.evidence,"correct":res.route==gold})
metrics={}
for k in labels:
    tp=matrix[k][k]; positives=sum(matrix[k].values()); predictions=sum(matrix[x][k] for x in labels)
    p=tp/predictions if predictions else 0;r=tp/positives if positives else 0
    metrics[k]={"precision":p,"recall":r,"f1":2*p*r/(p+r) if p+r else 0,"support":positives}
rep={"dataset":"36 manually authored synthetic scenarios, labels assigned before execution; no independent or field validation","n":len(cases),"accuracy":sum(x["correct"] for x in rows)/len(rows),"macro_f1":statistics.mean(x["f1"] for x in metrics.values()),"confusion_matrix":matrix,"per_class":metrics,"median_inference_ms":statistics.median(times),"rows":rows}
(ROOT/"benchmarks/results.json").write_text(json.dumps(rep,indent=2))
print(json.dumps({k:v for k,v in rep.items() if k!="rows"},indent=2))
