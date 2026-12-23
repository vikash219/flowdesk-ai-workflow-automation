# FlowDesk | AI workflow automation

**Local-first checkpoint — no paid hosting or live-provider calls.** OpenAI extraction, n8n orchestration and HubSpot contact verification adapters are implemented. See [deployment and acceptance test](DEPLOYMENT.md). Local tests use mocked provider HTTP contracts; a real provider run requires credentials and a working n8n runtime. The previous benchmark is the synthetic rules baseline.


A local-first, independent lead qualification and CRM workflow prototype. Inbound lead events enter a FastAPI service directly or through an importable n8n workflow. Evidence-based qualification, persistent review, state transitions, audit traces and an **approved-but-not-sent** outbox are implemented. No paid credentials, employer material or real customer data are required.

## Architecture

```mermaid
flowchart LR
    A[Inbound event] --> B[n8n webhook]
    B --> C[FastAPI intake]
    C --> D{Idempotency}
    D -- unique --> E[Evidence extraction]
    E --> F[Policy scoring]
    F --> G[(SQLite lead CRM)]
    G --> H[Human review dashboard]
    H -- approve --> I[(Approved outbox)]
    H -- reject --> J[Rejected]
    D -- replay --> K[Existing lead]
    I -. no external delivery .-> L[Future CRM/email connector]
```

The optional LLM extracts exact evidence excerpts through a configured OpenAI-compatible endpoint; output must contain only allowed keys and literal substrings from the input. This does **not** validate semantic entailment. The LLM cannot execute tools or approve a message. Default mode is deterministic.

## Quick start (API and interactive UI)

Python 3.12 recommended.
```sh
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt
uvicorn app:app --host 127.0.0.1 --port 8000
```
Open http://127.0.0.1:8000. Click **Load sample cases**, inspect a lead, edit its proposed follow-up, approve it to the outbox or reject it. Duplicate sample submissions are idempotent. CSV exports the lead queue. OpenAPI documentation at http://127.0.0.1:8000/docs.

Sample payload:
```sh
curl -X POST http://127.0.0.1:8000/api/leads \
  -H 'Content-Type: application/json' \
  -d '{"external_id":"example-001","name":"Alex","email":"alex@example.com","message":"We need CRM workflow automation. Please send a proposal. Budget $6000."}'
```

## n8n integration (runtime validation still pending)

Requires Docker Desktop or Docker Engine + Compose. Start both services:
```sh
docker compose up --build
```
Open http://127.0.0.1:5678, complete local setup, import `workflows/lead-intake.json`, and listen for a test event. Send the same JSON payload to the test webhook at http://127.0.0.1:5678/webhook-test/lead-intake. To use the production webhook URL, activate the workflow locally first. The HTTP Request node points to the container service `http://api:8000/api/leads`. It retries up to three attempts; unchanged event IDs prevent duplicate CRM writes. The demo workflow is intentionally inactive by default. Verify the imported node configurations in the n8n UI; Docker/n8n were not installed in the development environment, so this integration was not executed.

The supplied Compose file pins a documented stable version at the time of development. Check for security updates before deployment. For local experimentation only; never expose these ports publicly.

## Optional LLM

Set `LEAD_LLM_URL` to a trusted full OpenAI-compatible chat-completions endpoint, `LEAD_LLM_MODEL` to your chosen model, and `LEAD_LLM_KEY` securely if required; then select LLM mode in intake. Only the inquiry message is sent (which may itself contain personal information). Do not submit sensitive or proprietary text without authorization. An unavailable or malformed model response falls back to rules. No live provider evaluation has been done. No keys are included.

## Measured results

Run `python -m unittest discover -s tests -v`, `python local_smoke.py` and `python benchmark.py`. The HTTP smoke starts a loopback-only server on port 8765, uses temporary SQLite storage and disables all external providers. It verifies asset serving, ingestion, deduplication, approval, rejection, audit trace, outbox and CSV export.
Development run: **24/24 API and integration-contract tests passed**, including concurrent duplicate requests, approval races, malformed payloads, spam exclusion, webhook token checks, LLM fallback (mocked), CSV export and frontend asset serving.

36 manually authored synthetic scenarios, labels assigned before execution. The rule engine scored **29/36 (80.56%) overall routing accuracy**, macro F1 **79.90%**, qualified precision/recall **80%/80%**, discard recall **90%**. See `benchmarks/cases.json` and `benchmarks/results.json` for every case and confusion matrix. These are not field data or an independent evaluation. Classification misses include paraphrases, negation and unfamiliar spam types; the scores are not calibrated probabilities. No tuning performed after inspecting these results.

The optional browser smoke script is included; Chromium launch failed because the sandbox's executable wrapper points to a missing browser binary. JS syntax and API-served assets verified; full browser rendering and interaction require a working Chromium install.
```sh
pip install playwright
# Install Chromium independently; then set CHROMIUM to its executable.
python tests/browser_smoke.py
```

## Production gaps and safety boundaries

- This is **a local operational prototype**, not a production SaaS or real CRM deployment.
- SQLite is a local CRM-style store, not a live Salesforce or HubSpot connection. No external email sends or CRM updates occur. Approved outbox entries are explicitly marked not sent.
- API token optionally protects intake; dashboard and review endpoints assume a trusted local operator, not an authenticated multi-user deployment. Add authentication, authorization, TLS, secret management, consent/revocation and retention controls before internet exposure.
- Real CRM integration should use a scoped service account and approved outbox dispatcher with idempotency keys. Add retry/dead-letter processing, audit actor identity, rate limits, monitoring and durable job orchestration before production.
- External providers and n8n are optional and untested here. Docker compose and workflow JSON are provided for a follow-up integration run.
- Replace synthetic benchmark with independently labeled, consented and anonymized customer inquiries; run a held-out rules vs. LLM comparison with precision/recall, error slices, cost and latency before making commercial performance claims.

## References
- n8n webhook: https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.webhook/
- n8n HTTP request: https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.httprequest/
- n8n Docker: https://docs.n8n.io/hosting/installation/docker/

## Integration workflow

Webhook → n8n → OpenAI-backed evidence extraction → local inbox → human approval → n8n schedule → HubSpot test contact lookup/create/read-back. Follow-up messages are approved locally only, never delivered.

Run `python -m unittest discover -s tests -v` for 24 local tests and `python live_smoke.py` on a configured local or VM deployment for live acceptance.

## Reproducible local LLM pilot

[Benchmark v2 — public data, model hash, runnable code, and actual results](benchmark_v2/README.md). 24 inference cases: LLM 50.00% accuracy vs 50.00% existing baseline. Experimental evidence only; existing benchmark results and application behavior are unchanged.

## Interactive portfolio demo

The [browser-only demo source](docs/index.html) contains fixed, synthetic scenarios generated by the actual deterministic Python engine, not live LLM outputs. It lets visitors replay the decision trace and simulate approval in-memory. No credentials, server calls, real ticket creation, CRM updates, or messages are sent. **[Open the live public portfolio demo](https://vikash219.github.io/flowdesk-ai-workflow-automation/).** GitHub Pages is deployed from `main` / `docs`; the browser approval interaction was verified. The full API remains local-only.

### Second local model

Qwen2.5-1.5B-Instruct: 24 matched public-data pilot cases, accuracy 50.00%, macro F1 33.33%. Source reconstruction verified; a larger-scale shadow evaluation is reported below. [Results and reproducibility instructions](benchmark_v2/README.md).

New offline supervised proxy benchmark: 1124 held-out cases, TF-IDF + logistic regression 98.93% accuracy, 97.84% macro F1. [Actual local LLM API smoke](benchmark_v2/live-local-report.json) accepted 2/2 outputs with approval safeguards; not an external integration test.

## Verified larger-scale Qwen shadow benchmark (2026-12-23)

The [GitHub Actions run](https://github.com/vikash219/flowdesk-ai-workflow-automation/actions/runs/51347590047) completed successfully. The 4 logs contained compressed report blocks; their uncompressed bytes matched the SHA-256 values printed by CI. The combined evaluation contains 5,574 distinct row IDs (no overlap between shards). Metrics were pooled across rows, not averaged across shard-level macro F1 values. The Qwen2.5-1.5B-Instruct model SHA-256 is `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e`. This is a separate experimental shadow evaluation, not a change to the application default or a production certification.

| Metric | Existing baseline | Qwen 1.5B |
|---|---:|---:|
| Accuracy | 86.92% | 20.56% |
| Macro F1 | 48.84% | 20.25% |
| ham recall (n=4,827) | 100.00% | 8.27% |
| spam recall (n=747) | 2.41% | 100.00% |

The UCI SMS Spam Collection is a spam/ham proxy, not representative of CRM lead qualification. The LLM mislabeled most legitimate messages; the old rule baseline recalls very few spam messages. The separately reported supervised held-out proxy benchmark remains distinct from both. No live n8n/OpenAI/HubSpot acceptance test was conducted.

### Report integrity

| GitHub job | Uncompressed report SHA-256 |
|---|---|
| [158634557392](https://github.com/vikash219/flowdesk-ai-workflow-automation/actions/runs/51347590047/job/158634557392) | `1efc4fecc75e787611cb0e832064dd22a48c269d39ba862ba8989442ae17edd9` |
| [158634557751](https://github.com/vikash219/flowdesk-ai-workflow-automation/actions/runs/51347590047/job/158634557751) | `31c3fc201662c3d11e615d9a051cb4eb9d88004663408e45dbb29e21b2bc8acb` |
| [158634557861](https://github.com/vikash219/flowdesk-ai-workflow-automation/actions/runs/51347590047/job/158634557861) | `8e276a9f97f1e83d1cae0d51dc895bcfde83223da462fd5f426eb3e4dfc6f1d6` |
| [158634558087](https://github.com/vikash219/flowdesk-ai-workflow-automation/actions/runs/51347590047/job/158634558087) | `b50875efb7ac647319ed088bc4b5160cbbc5c28c401c401fba81c1260f4e130c` |
