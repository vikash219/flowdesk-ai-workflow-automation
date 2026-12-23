import os, tempfile, unittest, json, threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import app
from engine import qualify

class Workflow(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory()
        self.env=patch.dict(os.environ,{"LEAD_DB":self.t.name+"/test.db","LEAD_WEBHOOK_TOKEN":""})
        self.env.start(); self.client=TestClient(app)
        self.lead={"external_id":"trial","name":"Alex","email":"alex@example.com","message":"We need to automate our CRM workflow. Send a proposal. Budget $6000."}
    def tearDown(self):self.client.close();self.env.stop();self.t.cleanup()
    def submit(self,**updates):return self.client.post("/api/leads",json=self.lead|updates)
    def test_qualifies_and_traces(self):
        r=self.submit();self.assertEqual(r.status_code,200);x=r.json()["lead"];self.assertEqual(x["route"],"qualified");self.assertEqual(x["score"],85);self.assertEqual(x["status"],"pending_review")
        tr=self.client.get("/api/leads/"+x["id"]).json()["trace"];self.assertEqual([a["event"] for a in tr],["received","classified","pending_review"])
        self.assertEqual(self.client.get("/api/outbox").json(),[])
    def test_approved_outbox(self):
        i=self.submit().json()["lead"]["id"];r=self.client.post(f"/api/leads/{i}/decision",json={"decision":"approve","body":"Approved message"});self.assertEqual(r.json()["delivery"],"not_sent")
        out=self.client.get("/api/outbox").json();self.assertEqual(len(out),1);self.assertEqual(out[0]["status"],"approved_not_sent");self.assertEqual(out[0]["body"],"Approved message")
        self.assertEqual(self.client.post(f"/api/leads/{i}/decision",json={"decision":"approve"}).status_code,409)
    def test_reject(self):
        i=self.submit().json()["lead"]["id"];self.assertEqual(self.client.post(f"/api/leads/{i}/decision",json={"decision":"reject"}).json()["status"],"rejected");self.assertEqual(self.client.get("/api/outbox").json(),[])
    def test_duplicate_and_conflict(self):
        x=self.submit().json();y=self.submit().json();self.assertFalse(x["duplicate"]);self.assertTrue(y["duplicate"]);self.assertEqual(x["lead"]["id"],y["lead"]["id"]);self.assertEqual(self.submit(message="changed").status_code,409)
    def test_concurrent_duplicate(self):
        with ThreadPoolExecutor(max_workers=4) as pool: rs=list(pool.map(lambda _:self.submit().json(),range(4)))
        self.assertEqual(sum(not r["duplicate"] for r in rs),1)
    def test_discard(self):
        x=self.submit(message="Buy backlinks for your website.").json()["lead"];self.assertEqual(x["status"],"discarded");self.assertEqual(self.client.post(f"/api/leads/{x['id']}/decision",json={"decision":"approve"}).status_code,409)
    def test_invalid_payload(self):
        self.assertEqual(self.submit(email="bad").status_code,422);self.assertEqual(self.submit(message=" ").status_code,422)
    def test_llm_fallback(self):
        with patch("engine.model_extract",side_effect=ValueError("invalid")):
            x=self.submit(mode="llm").json()["lead"];self.assertEqual(x["method"],"rules-fallback")
    def test_model_literal_evidence(self):
        with patch("engine.model_extract",return_value={"intent":"proposal","fit":"CRM"}):
            self.assertEqual(qualify("CRM proposal","llm").route,"qualified")
    def test_model_only_spam_cannot_discard(self):
        with patch("engine.model_extract",return_value={"spam":"CRM","fit":"CRM","intent":"proposal"}):
            self.assertNotEqual(qualify("CRM proposal","llm").route,"discard")
    def test_model_cannot_override_spam(self):
        with patch("engine.model_extract",return_value={"fit":"CRM","intent":"proposal"}):
            self.assertEqual(qualify("Buy backlinks CRM proposal","llm").route,"discard")
    def test_token(self):
        with patch.dict(os.environ,{"LEAD_WEBHOOK_TOKEN":"secret"}):
            self.assertEqual(self.submit().status_code,401)
            self.assertEqual(self.client.post("/api/leads",json=self.lead,headers={"X-Workflow-Token":"secret"}).status_code,200)
    def test_csv_and_frontend(self):
        self.submit(name="=x");d=self.client.get("/api/export");self.assertIn("'=x",d.text);self.assertEqual(self.client.get("/").status_code,200);self.assertEqual(self.client.get("/ui.js").status_code,200)
    def test_approval_race(self):
        i=self.submit().json()["lead"]["id"]
        with ThreadPoolExecutor(max_workers=2) as pool: rs=list(pool.map(lambda _:self.client.post(f"/api/leads/{i}/decision",json={"decision":"approve"}).status_code,range(2)))
        self.assertEqual(sorted(rs),[200,409]);self.assertEqual(len(self.client.get("/api/outbox").json()),1)

if __name__=="__main__":unittest.main()
