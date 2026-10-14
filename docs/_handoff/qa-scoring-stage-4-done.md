# QA Scoring — Stage 4 (Vision / Multimodal) — DONE

> Extends `feat/conversation-qa-scoring` (ships in MR !324). Config-driven, no core-arch change.
> Text path UNCHANGED. PII-safe. NOT committed (orchestrator commits).

## What was built (V1–V4)

| # | Deliverable | File(s) | Status |
|---|-------------|---------|--------|
| V1 | `extract_image_urls(text)` — ordered/deduped https urls from `{"type":"image","file_url"\|"url":…}` blobs, cap `max_images` (default 6) | `services/runtime/scoring/images.py` (new, 84 LOC) | ✅ |
| V2 | Multimodal LLM path: OpenAI-compat vision content `[{text},{image_url}]`; SSRF-guarded fetch+base64 (ollama) / url passthrough (vLLM); anthropic image blocks; `images=None` → text unchanged | `ai/image_fetch.py` (new, 159), `ai/llm_openai_compat.py` (mod), `ai/llm_service.py` (mod, `complete(images=…)`) | ✅ |
| V3 | `vision` tier in config + `evaluate_rubric` routing (images→vision tier w/ urls; else text); Helm `LLM_*_VISION` (api+worker) | `api/config_infra.py`, `api/config.py`, `scoring/evaluate.py`, `infra/helm/agentops-{api,worker}/values.yaml` | ✅ |
| V4 | text-vs-vision benchmark on real image cases → per-case score+latency delta | `ai/eval/qa_vision_bench.py` (new, 195) | ✅ |

## Config surface (all read at call time; no scattered os.getenv outside config_infra)

| Env | Default | Purpose |
|-----|---------|---------|
| `LLM_PROVIDER_VISION` | `openai_compat` | vision tier provider |
| `LLM_BASE_URL_VISION` | `http://localhost:11434/v1` | vision endpoint (→ vLLM VL in prod) |
| `LLM_MODEL_VISION` | `qwen2.5vl:7b` | VL model (→ `Qwen2.5-VL` / gemma-VL in prod) |
| `LLM_IMAGE_MODE_VISION` | `auto` | `auto`\|`inline`\|`url` image delivery |
| `LLM_API_KEY_VISION` | (Secret, not ConfigMap) | vLLM bearer |
| `AGENTOPS_SCORING_VISION_ENABLED` | `true` | gate: route image convos to vision tier |
| `AGENTOPS_SCORING_MAX_IMAGES` | `6` | cap images/conversation |
| `AGENTOPS_IMAGE_HOST_ALLOWLIST` | `.fptcloud.com` | SSRF host-suffix allowlist |
| `AGENTOPS_IMAGE_MAX_BYTES` | `12 MiB` | per-image byte cap |
| `AGENTOPS_IMAGE_FETCH_TIMEOUT_S` | `20` | per-image fetch timeout |

## Key signatures
- `extract_image_urls(conversation_text, *, max_images=None) -> list[str]`
- `LLMService.complete(..., images: list[str] | None = None)` — text path unchanged when None
- `evaluate_rubric(text, rubric, *, tier="standard", vision_tier="vision", use_vision=None, ...)` — `None`=auto (gate+images), `True`=vision iff images (bench vision arm), `False`=never (bench text arm)
- `run_vision_bench(rubric, cases, *, text_tier, vision_tier, evaluate_fn=None, service=None, metadata=None)`

## Exit gate — evidence

1. **Static** ✅ — py_compile+ruff clean; all Stage-4 files ≤500 LOC (llm_service 500, images 84, image_fetch 159, llm_openai_compat 164, evaluate 288, qa_vision_bench 195). `config.py` pre-existing (+5 re-export lines only).
2. **Unit** ✅ — 19 vision tests + 75 existing scoring tests = **94 pass** (standalone, PYTHONPATH, port-forwarded cluster PG). Covers: extract (parse/cap/dedup/skip), multimodal build via mocked httpx (inline vs passthrough), SSRF guard (rejects 169.254/svc/ftp), size cap, vision routing (4 gate cases), config default+swap, benchmark delta+error math.
3. **E2E real** ✅ — ollama `qwen2.5vl:7b`, public FRT S3 images fetched HTTP 200 + inlined base64. 2 real image cases; VL judge referenced photo content the text model cannot read:
   - case `6a3e27a0…` (4 imgs): probe read "nước yến Nunest 70ml, 15% yến sào, collagen type II, vitamin K2, 208.000đ". vision 4.00 / text 6.50.
   - case `6914696e…` (6 imgs): probe read 3 creams "Dizigone Baby (VN), Green Tribu (Pháp), Natureplex A+D (US)". vision 4.50 / text 0.00.
4. **Benchmark** ✅ — real `run_vision_bench` (metadata threaded):

   ```
   case_id                  imgs   text  vision   delta   t_lat   v_lat
   6a3e27a0a97fb3ccac5f6d59    4   6.50    4.00   -2.50    9.88   41.20
   6914696ec1eb5196fa208476    6   0.00    4.50   +4.50   11.38   35.26
   VISION ADVANTAGE: case 6914696e delta=+4.50 — VL scored photo content text could not read.
   ```
5. **Config-swap** ✅ — `LLM_MODEL_VISION=gemma4-vl:latest` → resolved model `gemma4-vl:latest`; full remote set (`LLM_BASE_URL_VISION` + `LLM_MODEL_VISION=Qwen/Qwen2.5-VL-7B-Instruct` + `LLM_IMAGE_MODE_VISION=url`) → remote vLLM config. No code change.

## Deviations / decisions
- **Boundary fix**: threaded `metadata` (dataset_kind) through `run_vision_bench`→`_score_arm`→judge; without it the harness fails under the cluster's `AGENTOPS_AI_SYNTHETIC_ONLY` gate. CLI defaults `--dataset-kind synthetic`. (Found by running the harness live against the gated cluster — unit test alone would have missed it.)
- **Per-tier default model map** so the vision tier resolves to a VL model (text model can't read `image_url`).
- Baseline test count is **75** (grew across Stages 2–3), not 42 — all still pass.

## How to reproduce
```bash
# port-forward cluster PG (tests) + ensure ollama qwen2.5vl:7b pulled
kubectl port-forward -n ho-agentops-infra svc/postgres-postgresql 5432:5432 &
export PYTHONPATH=/tmp/frt-qa AGENTOPS_TEST_PG_URL=postgresql://agentops:agentops@localhost:5432/agentops
# unit
.venv/bin/python -m pytest services/tests/test_scoring_vision.py -n0 -q
# benchmark (real): --input xlsx from gitignored docs/requirements/ecom/
.venv/bin/python -m services.runtime.ai.eval.qa_vision_bench \
  --input '{"source":"xlsx","conn":{"path":"…/case thực tế.xlsx"},"fields":{"id":"session_id","text":"full_conversation"}}' \
  --text-tier standard --vision-tier vision --dataset-kind synthetic
```

## PII
`docs/requirements/ecom/**` stays gitignored. Committed tests use only synthetic `.fptcloud.com` urls + mocked httpx bytes — no real image bytes / conversation / PII in git. E2E read the gitignored xlsx at runtime only.
