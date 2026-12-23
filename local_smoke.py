"""Exercise the running HTTP service with an isolated database and no provider calls."""
import json
import os
import subprocess
import sys
import tempfile
import time
import httpx

with tempfile.TemporaryDirectory() as td:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("LEAD_", "HUBSPOT_"))}
    env.update(LEAD_DB=td + "/local.db", LEAD_PRODUCTION="false", HUBSPOT_TEST_MODE="false")
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", "8765"],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        with httpx.Client(base_url="http://127.0.0.1:8765", timeout=5, trust_env=False) as c:
            for _ in range(60):
                if server.poll() is not None:
                    raise RuntimeError("Local server exited")
                try:
                    h = c.get("/api/health")
                    h.raise_for_status()
                    break
                except httpx.HTTPError:
                    time.sleep(.15)
            else:
                raise RuntimeError("Server did not start")
            assert h.json()["llm_configured"] is False and h.json()["hubspot_configured"] is False
            for path in ("/", "/ui.js", "/style.css"):
                c.get(path).raise_for_status()

            def submit(ext, email, msg):
                payload = {"external_id": ext, "name": "Local Demo", "email": email, "message": msg, "mode": "rules"}
                response = c.post("/api/leads", json=payload)
                response.raise_for_status()
                return payload, response.json()

            p, a = submit("local-001", "demo@example.com", "We need CRM workflow automation. Please send a proposal. Budget $6000.")
            b = c.post("/api/leads", json=p).json()
            assert b["duplicate"] and b["lead"]["id"] == a["lead"]["id"]
            _, k = submit("local-002", "decline@example.com", "Can you send information on your services?")
            lead, other = a["lead"], k["lead"]
            approved = c.post("/api/leads/" + lead["id"] + "/decision", json={"decision": "approve"})
            approved.raise_for_status()
            rejected = c.post("/api/leads/" + other["id"] + "/decision", json={"decision": "reject"})
            rejected.raise_for_status()
            assert c.post("/api/leads/" + lead["id"] + "/decision", json={"decision": "approve"}).status_code == 409
            outbox = c.get("/api/outbox").json()
            assert len(outbox) == 1 and outbox[0]["status"] == "approved_not_sent"
            detail = c.get("/api/leads/" + lead["id"]).json()
            assert detail["crm"]["status"] == "pending"
            assert c.post("/api/crm/sync").json()["status"] == "not_configured"
            assert "demo@example.com" in c.get("/api/export").text
            print(json.dumps({
                "health": h.json(), "route": lead["route"], "score": lead["score"],
                "duplicate_detected": b["duplicate"], "approved": approved.json(),
                "rejected": rejected.json(), "crm_status": "pending; provider disabled",
                "outbox_records": len(outbox), "audit_events": [x["event"] for x in detail["trace"]],
                "dashboard_assets": "served", "csv_export": "pass",
            }, indent=2))
    finally:
        server.terminate()
        server.wait(timeout=10)
