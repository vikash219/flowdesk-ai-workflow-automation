import os, tempfile, unittest, json, base64
from unittest.mock import patch
import httpx
from fastapi.testclient import TestClient
from app import app
from crm import sync_contact
from engine import model_extract

class Integrations(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.env=patch.dict(os.environ,{"LEAD_DB":self.temp.name+"/test.db","LEAD_ADMIN_PASSWORD":"","LEAD_WEBHOOK_TOKEN":"","LEAD_PRODUCTION":"false","HUBSPOT_TEST_MODE":"true","HUBSPOT_ACCESS_TOKEN":"fake-test-token"})
        self.env.start()
        self.client=TestClient(app)
        self.payload={"external_id":"case-1","name":"Flow Desk","email":"flowdesk@example.com","company":"Example","message":"We need a CRM integration and a quote."}
    def tearDown(self):
        self.client.close();self.env.stop();self.temp.cleanup()
    def approve(self, **overrides):
        lead=self.client.post("/api/leads",json=self.payload|overrides).json()["lead"]
        self.client.post("/api/leads/"+lead["id"]+"/decision",json={"decision":"approve"})
        return lead
    def test_crm_only_after_approval(self):
        with patch("app.sync_contact",return_value="123") as sync:
            self.client.post("/api/leads",json=self.payload)
            self.assertEqual(self.client.post("/api/crm/sync").json()["status"],"idle")
            sync.assert_not_called()
            lead=self.approve()
            self.assertEqual(self.client.post("/api/crm/sync").json()["contact_id"],"123")
            self.assertEqual(self.client.post("/api/crm/sync").json()["status"],"idle")
            sync.assert_called_once()
            self.assertEqual(self.client.get("/api/leads/"+lead["id"]).json()["crm"]["status"],"synced")
    def test_retry_bounded(self):
        self.approve()
        with patch("app.sync_contact",side_effect=RuntimeError("network")):
            for i in range(5):
                x=self.client.post("/api/crm/sync").json()
                self.assertEqual(x["status"],"retry" if i<4 else "failed")
            self.assertEqual(self.client.post("/api/crm/sync").json()["status"],"idle")
    def test_create_and_verify_http_contract(self):
        calls=[]
        def handler(req):
            calls.append(req.method)
            self.assertEqual(req.headers["authorization"],"Bearer fake-test-token")
            if len(calls)==1:return httpx.Response(404)
            if req.method=="POST":
                self.assertEqual(json.loads(req.content)["properties"]["email"],"flowdesk@example.com")
                return httpx.Response(201,json={"id":"123"})
            return httpx.Response(200,json={"id":"123","properties":{"email":"flowdesk@example.com"}})
        self.assertEqual(sync_contact(self.payload,httpx.MockTransport(handler)),"123")
        self.assertEqual(calls,["GET","POST","GET"])
    def test_conflict_recovers_http_contract(self):
        responses=[httpx.Response(404),httpx.Response(409),httpx.Response(200,json={"id":"123","properties":{"email":"flowdesk@example.com"}})]
        self.assertEqual(sync_contact(self.payload,httpx.MockTransport(lambda _:responses.pop(0))),"123")
    def test_existing_contact_never_overwritten(self):
        def handler(req):
            self.assertEqual(req.method,"GET")
            return httpx.Response(200,json={"id":"123","properties":{"email":"flowdesk@example.com"}})
        self.assertEqual(sync_contact(self.payload,httpx.MockTransport(handler)),"123")
    def test_non_example_addresses_blocked(self):
        with self.assertRaises(ValueError):
            sync_contact(self.payload|{"email":"lead@real-company.test"},httpx.MockTransport(lambda _:self.fail("network called")))
    def test_disabled_crm(self):
        self.approve()
        with patch.dict(os.environ,{"HUBSPOT_TEST_MODE":"false"}):
            self.assertEqual(self.client.post("/api/crm/sync").json()["status"],"not_configured")
    def test_rejected_never_synced(self):
        lead=self.client.post("/api/leads",json=self.payload).json()["lead"]
        self.client.post("/api/leads/"+lead["id"]+"/decision",json={"decision":"reject"})
        self.assertEqual(self.client.post("/api/crm/sync").json()["status"],"idle")
    def test_auth_isolation(self):
        with patch.dict(os.environ,{"LEAD_PRODUCTION":"true","LEAD_ADMIN_PASSWORD":"test-admin","LEAD_WEBHOOK_TOKEN":"test-workflow"}):
            self.assertEqual(self.client.get("/api/leads").status_code,401)
            headers={"X-Workflow-Token":"test-workflow"}
            self.assertEqual(self.client.post("/api/leads",json=self.payload,headers=headers).status_code,200)
            self.assertEqual(self.client.get("/api/leads",headers=headers).status_code,401)
            self.assertEqual(self.client.get("/api/leads",auth=("flowdesk","test-admin")).status_code,200)
            self.assertEqual(self.client.post("/api/leads",json=self.payload,auth=("flowdesk","test-admin"),headers={"sec-fetch-site":"cross-site"}).status_code,403)
    def test_missing_production_credentials_fail_closed(self):
        with patch.dict(os.environ,{"LEAD_PRODUCTION":"true"}):
            self.assertEqual(self.client.get("/api/health").status_code,503)
    def test_model_http_contract_and_evidence(self):
        class Reply:
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def read(self,*args):return json.dumps({"choices":[{"message":{"content":'{"fit":"CRM","intent":"quote"}'}}]}).encode()
        def fake(req,timeout):
            self.assertEqual(req.get_header("Authorization"),"Bearer test")
            self.assertEqual(json.loads(req.data)["model"],"gpt-6.1-terra")
            return Reply()
        with patch.dict(os.environ,{"LEAD_LLM_URL":"https://api.openai.com/v1/chat/completions","LEAD_LLM_MODEL":"gpt-6.1-terra","LEAD_LLM_KEY":"test"}),patch("engine.urllib.request.urlopen",side_effect=fake):
            self.assertEqual(model_extract("CRM quote"),{"fit":"CRM","intent":"quote"})
            with self.assertRaises(ValueError):model_extract("unrelated")
