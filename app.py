"""Local demo service: durable CRM inbox, trace, idempotent ingestion and approval-only outbox."""
import csv, io, json, os, sqlite3, uuid, hashlib, hmac
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from fastapi import FastAPI, HTTPException, Header, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator
from engine import qualify, draft
import re, base64
from fastapi import Request
from crm import configured as crm_configured, sync_contact

ROOT=Path(__file__).parent
app=FastAPI(title="FlowDesk | Lead Automation", version="0.1.0")
def now():return datetime.now(timezone.utc).isoformat()
def dbpath():return os.getenv("LEAD_DB",str(ROOT/"leads.sqlite3"))
@contextmanager
def db():
    c=sqlite3.connect(dbpath(),timeout=10)
    c.row_factory=sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    c.execute("PRAGMA busy_timeout=10000")
    c.executescript("""
    CREATE TABLE IF NOT EXISTS leads(id TEXT PRIMARY KEY, external_id TEXT UNIQUE NOT NULL, payload_hash TEXT NOT NULL,
    name TEXT, email TEXT, company TEXT, message TEXT, source TEXT, score INTEGER, route TEXT, evidence TEXT, method TEXT, note TEXT,
    status TEXT, draft TEXT, created_at TEXT);
    CREATE TABLE IF NOT EXISTS trace(seq INTEGER PRIMARY KEY AUTOINCREMENT, lead_id TEXT REFERENCES leads(id), event TEXT, details TEXT, created_at TEXT);
    CREATE TABLE IF NOT EXISTS outbox(id TEXT PRIMARY KEY, lead_id TEXT UNIQUE REFERENCES leads(id), recipient TEXT, body TEXT, status TEXT, created_at TEXT);
    CREATE TABLE IF NOT EXISTS crm_sync(lead_id TEXT PRIMARY KEY REFERENCES leads(id), status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, contact_id TEXT, updated_at TEXT NOT NULL);
    """)
    try: yield c; c.commit()
    except: c.rollback(); raise
    finally:c.close()

class Lead(BaseModel):
    external_id:str=Field(min_length=1,max_length=120)
    name:str=Field(min_length=1,max_length=100)
    email:str=Field(min_length=3,max_length=254)
    company:str=Field(default="",max_length=120)
    message:str=Field(min_length=1,max_length=5000)
    source:str=Field(default="webhook",max_length=80)
    mode:Literal["rules","llm"]="rules"
    @field_validator("email")
    @classmethod
    def email_valid(cls,v):
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",v):raise ValueError("Invalid email")
        return v.lower()
    @field_validator("external_id","name","message")
    @classmethod
    def not_blank(cls,v):
        if not v.strip():raise ValueError("Blank value")
        return v.strip()

class Decision(BaseModel):
    decision:Literal["approve","reject"]
    body:str|None=Field(default=None,max_length=5000)

def event(c,i,event,details):
    c.execute("INSERT INTO trace(lead_id,event,details,created_at) VALUES(?,?,?,?)",(i,event,json.dumps(details),now()))
def public(row):
    d=dict(row);d.pop("payload_hash",None);d["evidence"]=json.loads(d["evidence"]);return d
def check_key(key):
    expected=os.getenv("LEAD_WEBHOOK_TOKEN")
    if expected and not hmac.compare_digest(expected,key or ""):raise HTTPException(401,"Invalid webhook token")

@app.middleware("http")
async def access_control(request:Request, call_next):
    password=os.getenv("LEAD_ADMIN_PASSWORD","")
    production=os.getenv("LEAD_PRODUCTION")=="true"
    key=os.getenv("LEAD_WEBHOOK_TOKEN","")
    if production and (not password or not key):
        return Response("Deployment credentials missing",status_code=503)
    if password:
        auth=request.headers.get("authorization","")
        expected="Basic "+base64.b64encode(("flowdesk:"+password).encode()).decode()
        admin=hmac.compare_digest(auth,expected)
        automation=request.url.path in {"/api/leads","/api/crm/sync"} and request.method=="POST" and key and hmac.compare_digest(request.headers.get("x-workflow-token",""),key)
        if not (admin or automation):
            return Response("Authentication required",status_code=401,headers={"WWW-Authenticate":'Basic realm="FlowDesk"'})
        # Reject cross-site browser mutations (automation uses bearer-style custom header).
        if admin and request.method=="POST" and request.headers.get("sec-fetch-site") in {"cross-site","same-site"}:
            return Response("Cross-site request rejected",status_code=403)
    return await call_next(request)

@app.get("/")
def home():return FileResponse(ROOT/"static"/"index.html")
@app.get("/style.css")
def style():return FileResponse(ROOT/"static"/"style.css")
@app.get("/ui.js")
def js():return FileResponse(ROOT/"static"/"ui.js")
@app.get("/api/health")
def health():return {"status":"ok","delivery":"local approved outbox only","llm_configured":bool(os.getenv("LEAD_LLM_URL") and os.getenv("LEAD_LLM_MODEL") and os.getenv("LEAD_LLM_KEY")),"hubspot_configured":crm_configured()}

@app.post("/api/leads")
def ingest(lead:Lead,x_workflow_token:str|None=Header(None)):
    if not os.getenv("LEAD_ADMIN_PASSWORD"):check_key(x_workflow_token)
    raw=lead.model_dump()
    digest=hashlib.sha256(json.dumps(raw,sort_keys=True).encode()).hexdigest()
    # Fast path avoids duplicate model calls on ordinary retries.
    with db() as c:
        prior=c.execute("SELECT * FROM leads WHERE external_id=?",(lead.external_id,)).fetchone()
        if prior:
            if prior["payload_hash"]!=digest:raise HTTPException(409,"External ID reused with different payload")
            return {"duplicate":True,"lead":public(prior)}
    q=qualify(lead.message,lead.mode)
    i=str(uuid.uuid4()); state="discarded" if q.route=="discard" else "pending_review"
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        prior=c.execute("SELECT * FROM leads WHERE external_id=?",(lead.external_id,)).fetchone()
        if prior:
            if prior["payload_hash"]!=digest:raise HTTPException(409,"External ID reused with different payload")
            return {"duplicate":True,"lead":public(prior)}
        c.execute("INSERT INTO leads VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(i,lead.external_id,digest,lead.name,lead.email,lead.company,lead.message,lead.source,q.score,q.route,json.dumps(q.evidence),q.method,q.note,state,draft(lead.name,q.route),now()))
        event(c,i,"received",{"source":lead.source})
        event(c,i,"classified",{"score":q.score,"route":q.route,"method":q.method,"evidence":q.evidence})
        event(c,i,state,{"external_delivery":False})
        return {"duplicate":False,"lead":public(c.execute("SELECT * FROM leads WHERE id=?",(i,)).fetchone())}

@app.get("/api/leads")
def leads():
    with db() as c:return [public(x) for x in c.execute("SELECT * FROM leads ORDER BY created_at DESC")]

@app.get("/api/leads/{i}")
def detail(i:str):
    with db() as c:
        r=c.execute("SELECT * FROM leads WHERE id=?",(i,)).fetchone()
        if not r:raise HTTPException(404,"Lead not found")
        return {"lead":public(r),"crm":dict(sync) if (sync:=c.execute("SELECT * FROM crm_sync WHERE lead_id=?",(i,)).fetchone()) else None,"trace":[dict(x)|{"details":json.loads(x["details"])} for x in c.execute("SELECT * FROM trace WHERE lead_id=? ORDER BY seq",(i,))]}

@app.post("/api/leads/{i}/decision")
def decide(i:str,d:Decision):
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        r=c.execute("SELECT * FROM leads WHERE id=?",(i,)).fetchone()
        if not r:raise HTTPException(404,"Lead not found")
        if r["status"]!="pending_review":raise HTTPException(409,"Only pending leads can be reviewed")
        state="approved" if d.decision=="approve" else "rejected"
        body=(d.body if d.body is not None else r["draft"]).strip()
        if state=="approved":
            if not body:raise HTTPException(400,"Approved body cannot be empty")
            c.execute("INSERT INTO outbox VALUES(?,?,?,?,?,?)",(str(uuid.uuid4()),i,r["email"],body,"approved_not_sent",now()))
        if state=="approved":
            c.execute("INSERT INTO crm_sync(lead_id,status,updated_at) VALUES(?,?,?)",(i,"pending",now()))
        c.execute("UPDATE leads SET status=? WHERE id=?",(state,i))
        event(c,i,state,{"delivery":"not_sent"})
        return {"status":state,"delivery":"not_sent"}

@app.get("/api/outbox")
def outbox():
    with db() as c:return [dict(x) for x in c.execute("SELECT * FROM outbox ORDER BY created_at DESC")]

@app.get("/api/export")
def export():
    output=io.StringIO();w=csv.writer(output)
    fields=["id","external_id","name","email","company","source","score","route","status","created_at"]
    w.writerow(fields)
    def safe(x):
        s=str(x or "")
        return "'"+s if s.lstrip().startswith(("=","+","-","@")) else s
    with db() as c:
        for r in c.execute("SELECT * FROM leads ORDER BY created_at DESC"):w.writerow([safe(r[k]) for k in fields])
    return Response(output.getvalue(),media_type="text/csv",headers={"Content-Disposition":"attachment; filename=leads.csv"})

@app.post("/api/crm/sync")
def sync_next(x_workflow_token:str|None=Header(None)):
    if not os.getenv("LEAD_ADMIN_PASSWORD"):check_key(x_workflow_token)
    if not crm_configured():return {"status":"not_configured"}
    # Serialize sync; bounded HTTP timeouts. Retry-safe at HubSpot by email lookup.
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        row=c.execute("""SELECT leads.*, crm_sync.attempts FROM crm_sync JOIN leads ON leads.id=crm_sync.lead_id
        WHERE crm_sync.status IN ('pending','retry') AND crm_sync.attempts<5 AND leads.status='approved'
        ORDER BY crm_sync.updated_at LIMIT 1""").fetchone()
        if not row:return {"status":"idle"}
        i=row["id"]; attempts=row["attempts"]+1
        try:
            contact_id=sync_contact(dict(row))
        except ValueError:
            status="blocked";contact_id=None
        except Exception:
            status="retry" if attempts<5 else "failed";contact_id=None
        else:status="synced"
        c.execute("UPDATE crm_sync SET status=?,attempts=?,contact_id=?,updated_at=? WHERE lead_id=?",(status,attempts,contact_id,now(),i))
        event(c,i,"crm_"+status,{"attempts":attempts,"contact_id":contact_id})
        return {"status":status,"lead_id":i,"contact_id":contact_id,"attempts":attempts}
