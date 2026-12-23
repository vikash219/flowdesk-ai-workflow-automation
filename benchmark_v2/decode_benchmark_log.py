"""Decode verified report blocks from a GitHub Actions job log, without raw source data."""
import argparse,base64,gzip,hashlib,json,re,sys
from pathlib import Path
PAT=re.compile(r'(?:^|\s)BENCHMARK_REPORT_(TASK|SHA256|PART|END)(?:=([^\s]+))?\s*$')
def decode(log):
 blocks=[];parts=[];sha=None;task=None
 for line in log.splitlines():
  m=PAT.search(line)
  if not m:continue
  k,v=m.groups()
  if k=="TASK":
   if sha is not None:raise ValueError("incomplete report before task marker")
   task=v
  elif k=="SHA256":
   if sha is not None:raise ValueError("nested report")
   if not re.fullmatch(r"[0-9a-f]{64}",v or ""):continue
   sha=v;parts=[]
  elif k=="PART":
   if sha is None or not re.fullmatch(r"[A-Za-z0-9+/=]+",v or ""):raise ValueError("invalid report part")
   parts.append(v)
  elif k=="END":
   if sha is None:raise ValueError("missing report hash")
   raw=gzip.decompress(base64.b64decode("".join(parts),validate=True))
   if hashlib.sha256(raw).hexdigest()!=sha:raise ValueError("report digest mismatch")
   d=json.loads(raw);assert d["task"] in {"rag","enterprise","ops","flowdesk","toolkit","doc"} and len(d["rows"])==d["sample"]
   if task is not None:assert task==d["task"]
   blocks.append(d);parts=[];sha=None;task=None
 if sha is not None:raise ValueError("unfinished report")
 if not blocks:raise ValueError("no report blocks")
 return blocks
if __name__=="__main__":
 p=argparse.ArgumentParser();p.add_argument("log");p.add_argument("--output",required=True);a=p.parse_args();out=Path(a.output);out.mkdir(parents=True,exist_ok=True)
 data=decode(Path(a.log).read_text())
 for i,d in enumerate(data):
  dest=out/(d["task"]+"-report.json")
  if dest.exists():raise FileExistsError(dest)
  dest.write_text(json.dumps(d,indent=2)+"\n")
  print(d["task"],d["sample"],"verified decoded rows")
