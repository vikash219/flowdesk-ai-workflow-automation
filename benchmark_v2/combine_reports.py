"""Combine nonoverlapping chunks from the same model/task; reject duplicates."""
import argparse,json,statistics
from pathlib import Path
from run_extended import metric
p=argparse.ArgumentParser();p.add_argument("--output",required=True);p.add_argument("--expected",type=int,required=True);p.add_argument("reports",nargs="+");a=p.parse_args()
reports=[json.loads(Path(f).read_text()) for f in a.reports]
r=reports[0].copy();rows=[]
for d in reports:
 assert d["task"]==r["task"] and d["model"]==r["model"] and d.get("prompt")==r.get("prompt") and d["mode"]==r["mode"],"incompatible reports"
 rows.extend(d["rows"])
assert len({x["id"] for x in rows})==len(rows)==a.expected,"duplicate or missing cases"
r.update(rows=rows,sample=len(rows),median_seconds=statistics.median(x["seconds"] for x in rows))
if "llm" in r:r.update(llm=metric(rows,"llm"),baseline=metric(rows,"baseline"))
else:
 for k,f in [("exact_match","exact_match"),("mean_token_f1","token_f1"),("source_exact_rate","literal_source"),("gated_exact_match","gated_exact"),("gated_mean_f1","gated_f1"),("gold_context_hit_rate","gold_context_hit")]:r[k]=statistics.mean(x[f] for x in rows)
Path(a.output).write_text(json.dumps(r,indent=2)+"\n")
