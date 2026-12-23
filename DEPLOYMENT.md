# FlowDesk deployment and live verification

Status: implementation and local contract tests complete; provider credentials, Docker runtime, VM and live verification are not yet available. No external emails are sent. The CRM sync is restricted to synthetic example-domain contacts. Do not reuse a production CRM token.

## No-cost local deployment (recommended for portfolio development)

For the dashboard and API only, no Docker, cloud account, API key or CRM subscription is needed. Install Python 3.12, then:

```sh
git clone https://github.com/vikash219/flowdesk-ai-workflow-automation.git
cd flowdesk-ai-workflow-automation
python -m venv .venv
# macOS/Linux: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000 on the same computer. Use synthetic sample cases; do not use private customer information. Open a second terminal in the project with the virtual environment active and run `python local_smoke.py`. It runs independently on port 8765 and does not change your demo database.

For local n8n, install Docker Engine/Desktop and Compose separately. Copy `.env.example` to `.env` and set unique random values for `LEAD_ADMIN_PASSWORD`, `LEAD_WEBHOOK_TOKEN`, and `N8N_ENCRYPTION_KEY` locally. Leave the OpenAI key and HubSpot token blank and `HUBSPOT_TEST_MODE=false` for a zero-provider-cost setup. Generate random values using `python -c "import secrets; print(secrets.token_urlsafe(32))"` separately for each value. Store them only in the local .env; never commit or share them.

Run `docker compose up -d --build`, then follow the workflow-import and Header Auth instructions below, using localhost rather than SSH tunneling. Without OpenAI credentials, the workflow falls back to deterministic rules; CRM sync reports not configured. No email delivery is implemented. The real-provider acceptance test is optional and will not pass until both providers are configured. Docker and n8n execution were not available in the development environment.

The following cloud VM and HTTPS instructions are optional and should not be performed for local-only use.

## Prerequisites

- Linux VM with Docker Engine and Compose plugin; 2 vCPU and 4 GB RAM is a reasonable starting point, not a measured capacity.
- A DNS hostname pointing at the VM for public HTTPS.
- An OpenAI API project with billing and an API key. Default model gpt-6.1-terra is configurable.
- A separate HubSpot test workspace and private-app access token with CRM contact read/write only.
- Firewall permitting SSH from trusted sources and TCP 80/443 for the HTTPS proxy; no public 8000/5678.
- Never commit or share .env. Use the VM's secret storage or protected file. Set long random admin password, workflow token and n8n encryption key; preserve the encryption key across restarts.

## Boot

```sh
git clone https://github.com/vikash219/flowdesk-ai-workflow-automation.git
cd flowdesk-ai-workflow-automation
umask 077
cp .env.example .env
chmod 600 .env
# Fill .env securely on VM; set HUBSPOT_TEST_MODE=true only for the test workspace.
docker compose up -d --build
docker compose ps
```

Create an SSH tunnel from your machine to the VM for the n8n editor:
```sh
ssh -L 5678:127.0.0.1:5678 -L 8000:127.0.0.1:8000 user@your-vm
```
Open localhost:5678, finish owner setup, import both JSON files from workflows.
Create an n8n Header Auth credential, name X-Workflow-Token, value the secret LEAD_WEBHOOK_TOKEN.
Assign it to the intake Webhook and both HTTP Request nodes. Publish/activate both workflows.
The intake workflow forces LLM mode. The sync workflow runs every minute and only processes approved contacts.
The dashboard is served on localhost:8000, with HTTP Basic login user flowdesk and LEAD_ADMIN_PASSWORD.

For HTTPS, confirm DNS first and run:
```sh
docker compose -f compose.yaml -f compose.public.yaml up -d --build
```
The public endpoint is password-protected. Do not share the live administrator password publicly. A separate rate-limited, read-only or isolated public demo should be added before unrestricted public use; never expose shared lead data or allow anonymous paid API calls.

## Live acceptance test

Run on the VM, after configuring workflows. Export the two required variables securely into the shell or use a script that reads the protected .env; never print them.
```sh
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python live_smoke.py
```

The smoke test uses only a uniquely generated example.com address. It must verify actual n8n intake, real LLM provenance (fallback fails the test), duplicate replay, human approval, scheduled CRM sync, and a verified HubSpot contact ID. Confirm the resulting contact in the test workspace. No actual email is sent.

## Known limitations

- Local tests use mocked provider HTTP contracts; no claim of a real provider call before the live smoke passes.
- The single-instance SQLite design serializes CRM sync over bounded HTTP requests; use a durable lease-based queue and PostgreSQL for substantial load.
- No public anonymous demo or multi-user identity yet. The protected VM is the first live environment. Add isolated demo sessions, rate limits, abuse prevention and cost controls before public access.
- CRM creation is deliberately limited to example-domain contacts; existing contacts are read but never changed.
- Workflow token access is limited to intake and CRM sync, not read or approval actions.
- Benchmarks are synthetic rule-baseline results, not an OpenAI model benchmark. Run a real-model comparison after service access is available.
- n8n workflow import and Docker image pull have not been executed in this environment.
