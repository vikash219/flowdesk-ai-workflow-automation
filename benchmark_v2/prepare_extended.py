"""Reconstruct fixed pilot cases from pinned public source artifacts. Keep raw data local."""
import argparse, hashlib, json, re
from pathlib import Path

BLOBS={
 "sms":"02462fc99afb936b869333c27668d872b252c811",
 "clinc":"7a7b26c5f2dfbbf213f3e67d2dd0727e1af545aa",
 "policy":"84df9d87ff0b0a67a59d72bbab371b8cb204f283",
 "rows":"4f901851955111fc7de16095f68afff332f02bfa",
 "corpus":"7544461e8ad99b24ea4f0f266fbfb68d79588a2a",
 "cuad":"16cb5c6aa4733bcaf46e24a1ee868b47a6731461",
}
def checked(path,kind):
 raw=Path(path).read_bytes();actual=hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
 if actual!=BLOBS[kind]:raise ValueError(f"Source blob mismatch for {kind}: {actual}; expected {BLOBS[kind]}")
 return raw.decode("utf-8")
def pick(a,n):
 if len(a)<n:raise ValueError("Insufficient source examples")
 return [a[int((i+.5)*len(a)/n)] for i in range(n)]
def save(path,data):path.write_text(json.dumps(data,ensure_ascii=False),encoding="utf-8")
def select_manifest(data, manifest):
 by_id={r["id"]:r for r in data};selected=[]
 for entry in manifest:
  row=by_id[entry["id"]]
  for field in ("text","context"):
   key=field+"_sha256"
   if key in entry and hashlib.sha256(row[field].encode()).hexdigest()!=entry[key]:
    raise ValueError(f"Sample hash mismatch: {entry['id']}")
  selected.append(row)
 return selected
def prepare(a):
 out=Path(a.output);out.mkdir(parents=True,exist_ok=True)
 manifest=json.loads((Path(__file__).parent/"manifest.json").read_text())
 if a.task=="flowdesk":
  lines=[x for x in re.split(r"\r?\n",checked(a.source,"sms")) if "\t" in x]
  sms=[{"id":f"sms:{i+1}","text":v.split("\t",1)[1],"gold":v.split("\t",1)[0]} for i,v in enumerate(lines)]
  if len(sms)!=5574:raise ValueError("Expected 5574 messages")
  data=sms if a.full else select_manifest(sms,manifest)
  save(out/"sms-full.json",sms);save(out/"flowdesk.json",data)
 elif a.task in ("ops","toolkit"):
  clinc=json.loads(checked(a.source,"clinc"))
  items=[{"id":f"{split}:{i}","text":t,"label":l} for split in ("test","oos_test") for i,(t,l) in enumerate(clinc[split])]
  if a.task=="ops":
   pos=["sync_device","reset_settings","find_phone","change_language","change_volume","smart_home"]
   neg=["weather","travel_suggestion","restaurant_reservation","nutrition_info","meal_suggestion","book_flight"]
   data=[]
   for labels,gold in ((pos,"device_support"),(neg,"out_of_scope")):
    for l in labels:data.extend([dict(x,gold=gold) for x in ([x for x in items if x["label"]==l] if a.full else pick([x for x in items if x["label"]==l],2))])
  else:
   policy=json.loads(checked(a.policy,"policy"));rows=json.loads(checked(a.rows,"rows"))
   data=[]
   for gold in ["information","secure_handoff","urgent_handoff","abstain"]:
    for x in ([x for x in items if policy.get(x["label"],["abstain"])[0]==gold] if a.full else pick([x for x in items if policy.get(x["label"],["abstain"])[0]==gold],6)):
     hit=next((r for r in rows if r["query"]==x["text"] and r["gold_intent"]==x["label"]),None)
     data.append(dict(x,gold=gold,baseline=hit["route"] if hit else "missing"))
  save(out/(a.task+".json"),data if a.full else select_manifest(data,manifest))
 elif a.task in ("rag","enterprise"):
  corpus=json.loads(checked(a.source,"corpus"));docs=corpus["documents"];byid={d["id"]:d for d in docs}
  q=[q for q in corpus["queries"] if (q["answerable"] and q.get("answers") and q["gold"] in byid) if a.full or q["id"] in {v["id"] for v in manifest}]
  data=[{"id":q["id"],"question":q["question"],"answers":q["answers"],"gold":q["gold"],"role":q["role"],"oracle":byid[q["gold"]]["text"]} for q in q]
  save(out/"qa.json",data if a.full else select_manifest(data,manifest));save(out/"corpus-docs.json",[{k:d[k] for k in ("id","role","text")} for d in docs])
 elif a.task=="doc":
  cuad=json.loads(checked(a.source,"cuad"));eligible=[]
  wanted={x["id"]:x for x in manifest}
  def jslen(t):return len(t.encode("utf-16-le"))//2
  def jsslice(t,lo,hi):return t.encode("utf-16-le")[lo*2:hi*2].decode("utf-16-le")
  for c in cuad["data"]:
   for p in c["paragraphs"]:
    for qa in p["qas"]:
     if (not a.full and qa["id"] not in wanted) or not qa.get("answers"):continue
     z=qa["answers"][0];context=p["context"];start=z["answer_start"];text=z["text"]
     if not text or jslen(text)>240 or jsslice(context,start,start+jslen(text))!=text:continue
     lo=max(0,start-250) if a.full else wanted[qa["id"]]["context_start"];hi=min(jslen(context),start+jslen(text)+250) if a.full else wanted[qa["id"]]["context_end"]
     answers=[v["text"] for v in qa["answers"] if lo<=v["answer_start"] and v["answer_start"]+jslen(v["text"])<=hi and jsslice(context,v["answer_start"],v["answer_start"]+jslen(v["text"]))==v["text"]]
     eligible.append({"id":qa["id"],"question":qa["question"],"answers":answers,"context":jsslice(context,lo,hi),"title":c["title"],"context_start":lo,"context_end":hi})
  save(out/"doc.json",eligible if a.full else select_manifest(eligible,manifest))
 print("Prepared",a.task,"in",out)
if __name__=="__main__":
 p=argparse.ArgumentParser();p.add_argument("task",choices=["flowdesk","ops","toolkit","rag","enterprise","doc"]);p.add_argument("--source",required=True);p.add_argument("--full",action="store_true",help="Prepare all eligible public cases rather than fixed pilot IDs");p.add_argument("--policy");p.add_argument("--rows");p.add_argument("--output",default="inputs");prepare(p.parse_args())
