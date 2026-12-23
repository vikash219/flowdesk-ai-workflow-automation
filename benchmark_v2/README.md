# Public-data, local LLM pilot (2026-12-23)

**Experimental, not a production quality claim.** The measured result is from actual CPU inference, with no API calls or external side effects. Existing evaluations remain intact. The small quantized model is not approved for application decisions. A larger evaluation and stronger model are required before activation.

## Dataset and task

UCI SMS Spam Collection (5,574 real-world labelled SMS messages), pinned public mirror. [UCI dataset/CC BY 4.0](https://doi.org/10.24432/C5CC84).

Spam/ham is a proxy for inbound screening, not commercial lead qualification or conversion. Balanced 24-case shadow LLM sample and existing discard rule evaluated on all 5,574. No raw messages or CRM records published. No CRM/n8n/SMTP calls.

Source file Git blob hashes are enforced by `prepare_pilot.py`. Fixed case IDs are in `manifest.json`; input hashes are recorded in the report. Raw data is downloaded locally rather than redistributed here. Data licenses and original attribution still apply. The benchmark lexical ranker is copied from [RAG Reliability Lab at the audited commit](https://github.com/vikash219/rag-reliability-lab/tree/be0d6f352180278cfb08738db83c80087c04b6dc).

## Recorded results

| Metric | Result |
|---|---:|
| Inference cases | 24 |
| Existing baseline accuracy | 50.00% |
| LLM accuracy | 50.00% |
| LLM macro F1 | 43.75% |
| Full 5,574-case rule baseline accuracy | 86.92% |
| Full-data rule macro F1 | 48.84% |
| Median per-case local inference | 1.014 s |

Model: [Qwen2.5-0.5B-Instruct Q4_K_M](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF), official SHA-256 `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`; llama-cpp-python 0.3.38, CPU, two threads, 1024-token context, greedy temperature 0, seed 42. Classification constrained to one-letter grammar; generation max 24 tokens and a literal source gate. Latency varies with hardware. Exact match is case/punctuation normalized (not the official SQuAD scorer). A literal span must still be judged for correctness; source gating does not guarantee correct answers.

## Reproduce

From the repository root (Python 3.11+; C++ build tools may be needed):

```bash
cd benchmark_v2
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
mkdir -p inputs
curl -fL 'https://raw.githubusercontent.com/veermshah/cs6350-sms-spam-dataset/9df7a1394fcff360bdbe94d1b530937ad7c3af7d/SMSSpamCollection' -o inputs/sms.txt
python prepare_pilot.py flowdesk --source inputs/sms.txt --output inputs
curl -fL 'https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf' -o inputs/model.gguf
python run_pilot.py --model inputs/model.gguf --threads 2 --output-dir rerun flowdesk
python verify_report.py flowdesk-report.json rerun/flowdesk-report.json
```

The verifier recomputes saved row-level aggregates without inference; it does not independently validate gold annotations or the aggregate-only full-data rule benchmark. Compare row IDs, input hashes, predictions, and aggregates, not wall-clock timings. The benchmark pilot itself ran locally; the portable download path has not been independently rerun on a fresh clone in this environment. No inference is added to the application, no external service is called, and no model weights are committed. Preserve existing rules and approval boundaries.

Next: evaluate a stronger model on a larger held-out set, include negative/adversarial examples and confidence intervals, establish task-specific acceptance criteria, and only then consider optional shadow-mode application integration.

## Second model and full-split preparation (2026-12-23)

The same 24 pilot inputs were independently run with the official Qwen2.5-1.5B-Instruct Q4_K_M weights (SHA256 `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e`), llama-cpp-python 0.3.38, CPU, four threads, greedy decoding and the original prompt. Result: **accuracy 50.00%, macro F1 33.33%**. See [row-level results](flowdesk-qwen15-report.json). Both models' aggregates were verified; the source reconstruction script was executed from staged raw, pinned source artifacts and reproduced every original prepared input exactly. [Reconstruction evidence](flowdesk-reconstruction.json). This was not a fresh-clone dependency installation.

The full eligible dataset was also prepared (sms-full.json: 5574; flowdesk.json: 5574). Full-split LLM inference **has not yet been run**. Do not market pilot accuracy as a full-dataset result. The scalable runner supports bounded disjoint chunks and the combiner verifies matching models and expected unique case count.

To reproduce the second model pilot, follow earlier download/preparation instructions and substitute:
```bash
curl -fL 'https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf' -o inputs/model15.gguf
python run_extended.py --model inputs/model15.gguf --threads 4 --output-dir rerun15 flowdesk
python verify_models.py flowdesk-qwen15-report.json rerun15/flowdesk-report.json
```

For a full benchmark, use the same source flags as the earlier prepare command but with `prepare_extended.py --full --output full_inputs`. Run `python run_extended.py --model inputs/model15.gguf --threads 4 --data-dir full_inputs --all-qa --offset 0 --limit 100 --output-dir chunk000 flowdesk`, then repeat at offsets 100, 200, etc., each with a unique output directory. Set the final chunk limit to the remaining count. Combine the chunk files using `python combine_reports.py --expected N --output whole-report.json chunk*/flowdesk-report.json`, where N is the eligible case count (not corpus-document count). Verify using `python verify_models.py whole-report.json`. A long CPU run can take hours. Full-split chunk execution has not been independently completed yet.

### Supervised proxy baseline (not an LLM)

Training 4450 and held-out testing 1124 cases. Existing rule accuracy 85.85%; word/character TF-IDF + logistic regression accuracy 98.93%, macro F1 97.84%. normalized exact-text group holdout, seed=42. This classifier is an offline control only, not deployed to the app or a business outcome claim. Run with scikit-learn==1.8.0: `python classical_baseline.py flowdesk --source inputs/sms.txt --root .. --output supervised-rerun.json`. No raw input texts in output. [Report](supervised-report.json).

### Real local application LLM smoke

[Local end-to-end report](live-local-report.json): 2/2 model outputs accepted; approval, duplicate handling and safety checks passed. The original prompt triggered fallback on both cases. The revised extraction prompt filters ungrounded fields and prevents model-only spam discard. The qualified sample became review, showing incomplete intent extraction; this is not complete qualification accuracy. 25 local unit tests passed. HubSpot and n8n still require live configuration and runtime. Run `python live_local_acceptance.py --model inputs/model15.gguf --project flowdesk --root ..` from benchmark_v2 after installing both app and benchmark requirements. The tiny HTTP adapter binds only to loopback. Never expose it publicly. Synthetic smoke inputs, not field examples.

## Full-split CPU evaluation workflow

[Full public-data LLM benchmark workflow](../.github/workflows/full-benchmark.yml) runs 5574 eligible cases in 4 non-overlapping shards using the prior Qwen2.5-1.5B grammar-constrained method and standard GitHub-hosted public-repository runners. The workflow checks dataset blob IDs, model checksum, exact shard size and row aggregates. It uses no paid API, no deployment, no repository secrets, no artifact or cache storage; reports containing IDs, hashes, labels and metrics are emitted as compressed base64 job-log segments and shard metrics in job summaries. No raw input content is emitted. Runs are one-shot on workflow-file changes or manual dispatch, not scheduled or triggered by normal commits. **Full split accuracy is pending until all shards succeed and are combined**, not a claim that the workflow already completed. Retrieve reports via the job logs and combine using `combine_reports.py` with expected 5574 unique rows. Standard public runner execution is free per GitHub's billing documentation; no larger runner configured.
