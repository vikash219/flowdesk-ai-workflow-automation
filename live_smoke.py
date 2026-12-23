"""Run only against an authorized test deployment after importing both n8n workflows.
Fails closed if the real LLM or HubSpot is not verified. Creates a synthetic contact.
"""
import os, time, uuid
import httpx
base=os.getenv("FLOWDESK_URL","http://127.0.0.1:8000").rstrip("/")
hook=os.getenv("N8N_WEBHOOK_URL","http://127.0.0.1:5678/webhook/lead-intake")
token=os.environ["LEAD_WEBHOOK_TOKEN"]
auth=("flowdesk",os.environ["LEAD_ADMIN_PASSWORD"])
suffix=uuid.uuid4().hex[:10]
payload={"external_id":"live-"+suffix,"name":"FlowDesk Test","email":"flowdesk-"+suffix+"@example.com","message":"We need to automate our CRM and would like a proposal by next week. Budget is $5000.","source":"live-smoke"}
with httpx.Client(timeout=60) as c:
    h=c.get(base+"/api/health",auth=auth);h.raise_for_status()
    assert h.json()["llm_configured"] and h.json()["hubspot_configured"],"Missing integration configuration"
    def ingest():
        r=c.post(hook,headers={"X-Workflow-Token":token},json=payload);r.raise_for_status();return r.json()
    first=ingest();lead=first["lead"];assert lead["method"]=="llm","OpenAI failed or fell back"
    assert lead["route"]=="qualified" and lead["status"]=="pending_review",lead
    second=ingest();assert second["duplicate"] and second["lead"]["id"]==lead["id"]
    detail=base+"/api/leads/"+lead["id"]
    assert c.get(detail,auth=auth).json()["crm"] is None
    r=c.post(detail+"/decision",auth=auth,json={"decision":"approve"});r.raise_for_status();assert r.json()["delivery"]=="not_sent"
    for _ in range(30):
        r=c.get(detail,auth=auth);r.raise_for_status();data=r.json()
        if data["crm"] and data["crm"]["status"]=="synced":
            assert data["crm"]["contact_id"]
            print({"result":"LIVE PASS","lead":lead["id"],"hubspot_contact_id":data["crm"]["contact_id"],"method":lead["method"],"email_sent":False});break
        time.sleep(5)
    else:raise RuntimeError("HubSpot sync not verified through scheduled n8n workflow")
