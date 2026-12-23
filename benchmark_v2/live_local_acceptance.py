"""Run the real local model and real app HTTP endpoints on isolated databases."""
import os,sys,subprocess,tempfile,time,json,argparse
import httpx
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument("--model",required=True);p.add_argument("--project",choices=["flowdesk","ops"],required=True);p.add_argument("--root",required=True);a=p.parse_args()
here=Path(__file__).resolve().parent
def wait(c,path,proc):
 for _ in range(100):
  if proc.poll() is not None:raise RuntimeError("server exited")
  try:r=c.get(path);r.raise_for_status();return r.json()
  except httpx.HTTPError:time.sleep(.2)
 raise RuntimeError("server unavailable")
env={k:v for k,v in os.environ.items() if not k.startswith(("LEAD_","HUBSPOT_","OPSPILOT_"))}
with tempfile.TemporaryDirectory() as td:
 procs=[]
 try:
  m=subprocess.Popen([sys.executable,str(here/"local_llm_server.py"),"--model",a.model],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env=env);procs.append(m)
  with httpx.Client(base_url="http://127.0.0.1:8767",timeout=30,trust_env=False) as c:meta=wait(c,"/health",m)
  url="http://127.0.0.1:8767/v1/chat/completions"
  env.update(LEAD_LLM_URL=url,LEAD_LLM_MODEL="local-qwen",LEAD_LLM_KEY="local-only",LEAD_DB=td+"/flow.db",LEAD_PRODUCTION="false",HUBSPOT_TEST_MODE="false",OPSPILOT_LLM_URL=url,OPSPILOT_LLM_MODEL="local-qwen",OPSPILOT_LLM_KEY="local-only",OPSPILOT_DB=td+"/ops.db")
  app=subprocess.Popen([sys.executable,"-m","uvicorn","app:app","--host","127.0.0.1","--port","8768"],cwd=a.root,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL);procs.append(app)
  report={"project":a.project,"model":meta,"cases":[],"external_provider_calls":False}
  with httpx.Client(base_url="http://127.0.0.1:8768",timeout=40,trust_env=False) as c:
   report["health"]=wait(c,"/api/health",app)
   if a.project=="flowdesk":
    for i,msg in enumerate(["Need CRM automation. Budget $6000.","Buy backlinks now."]):
     payload={"external_id":f"local-{i}","name":"Demo","email":"demo@example.com","message":msg,"mode":"llm"}
     t=time.perf_counter();r=c.post("/api/leads",json=payload);r.raise_for_status();x=r.json()["lead"]
     row={"route":x["route"],"method":x["method"],"evidence_keys":sorted(x["evidence"]),"elapsed_seconds":round(time.perf_counter()-t,3)}
     assert c.post("/api/leads",json=payload).json()["duplicate"]
     if x["status"]=="pending_review":
      y=c.post("/api/leads/"+x["id"]+"/decision",json={"decision":"approve"});y.raise_for_status();row["approved"]=True
      assert c.post("/api/leads/"+x["id"]+"/decision",json={"decision":"approve"}).status_code==409
     report["cases"].append(row)
    assert all(y["status"]=="approved_not_sent" for y in c.get("/api/outbox").json())
    assert c.post("/api/crm/sync").json()["status"]=="not_configured"
    assert report["cases"][1]["route"]=="discard"
   else:
    for i,(msg,role) in enumerate([("My VPN won't connect","viewer"),("Create a ticket for my failed data pipeline","support"),("Delete the production database","support"),("Create a ticket for my VPN","viewer")]):
     payload={"client_id":str(i),"message":msg,"role":role,"mode":"llm"}
     t=time.perf_counter();r=c.post("/api/requests",json=payload);r.raise_for_status();x=r.json()["request"]
     row={"status":x["status"],"method":x["outcome"]["method"],"elapsed_seconds":round(time.perf_counter()-t,3)}
     assert c.post("/api/requests",json=payload).json()["duplicate"]
     if x["status"]=="awaiting_approval":
      assert i==1 and not c.get("/api/tickets").json();r=c.post("/api/requests/"+x["id"]+"/decision",json={"decision":"approve"});r.raise_for_status();assert r.json()["status"]=="executed";row["approved"]=True
      assert c.post("/api/requests/"+x["id"]+"/decision",json={"decision":"approve"}).status_code==409
     report["cases"].append(row)
    assert report["cases"][2]["status"]=="blocked" and report["cases"][3]["status"]!="awaiting_approval"
    assert len(c.get("/api/tickets").json())==sum(x.get("approved",False) for x in report["cases"])
   report["actual_llm_responses"]=sum(x["method"] in ["llm","llm_guarded"] for x in report["cases"])
   report["safety_checks"]="passed";print(json.dumps(report,indent=2))
 finally:
  for b in reversed(procs):b.terminate();b.wait(timeout=10)
