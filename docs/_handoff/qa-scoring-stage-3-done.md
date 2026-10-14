# QA Scoring — Stage 3 (Calibration harness + model-tier deploy config + thin capability) DONE

> Feature: generic Conversation/Document QA scoring · Plan: `docs/plans/conversation-qa-scoring.html`
> SDD: `docs/design/conversation-qa-scoring.html` (Stage-3 sections appended)
> Scope delivered: **D8** (model×case bake-off / golden-calibration harness) + **D9** (helm ConfigMap
> LLM tier keys, ollama→vLLM config-only swap) + **thin composer follow-up** (descriptor-only registration).
> Reuses Stage 1/2 untouched: `scoring/{rubric,aggregate,evaluate,fetch,report,sink,pipeline}.py`,
> provider-agnostic `llm_service` + `config_infra.get_llm_tier_config`, migration `qa_scores`.
>
> **NO senior-review / NO security-scan / NO git commit here** — those are separate later steps.

## Files created / changed (Stage 3 only)

**D8 — bake-off harness**
- `services/runtime/ai/eval/qa_scoring_bakeoff.py` — NEW (354 LOC). Generic model×case grid + golden MAE.
- `services/tests/test_qa_scoring_bakeoff.py` — NEW (12 tests, mocked judge; pure-logic, no LLM/DB/PII).
- `score_run.py` (repo root) — **DELETED** (folded into the harness; was untracked → no `git rm`).

**D9 — helm model-tier ConfigMap keys**
- `infra/helm/agentops-api/values.yaml` — MOD: 8 `LLM_*_{LIGHT,STANDARD,HEAVY}` env keys + `LLM_API_KEY_<TIER>` secret-path doc.
- `infra/helm/agentops-worker/values.yaml` — MOD: same 8 tier env keys (worker imports the same config).

**Composer follow-up (thin)**
- `services/runtime/scoring/pipeline.py` — MOD: added `bakeoff_entrypoint` to `CONVERSATION_QA_CAPABILITY`
  (data-only link capability→D8 harness; no core-composer coupling).

**Docs / config**
- `.gitignore` — MOD: block real-PII `docs/requirements/ecom/**` + `*.golden.json` + `qa_bakeoff_report*.json`.
- `docs/design/conversation-qa-scoring.html` — MOD: appended Stage-3 SDD sections + Context7 + decisions.
- `docs/_handoff/qa-scoring-stage-3-done.md` — NEW (this file).

## D9 — helm tier keys (rendered, verified)

Both `agentops-api` + `agentops-worker` ConfigMaps now carry:
```
LLM_PROVIDER_LIGHT=openai_compat     LLM_BASE_URL_LIGHT=http://localhost:11434/v1     LLM_MODEL_LIGHT=qwen3:30b-a3b-instruct-2507-q4_K_M
LLM_PROVIDER_STANDARD=openai_compat  LLM_BASE_URL_STANDARD=http://localhost:11434/v1  LLM_MODEL_STANDARD=qwen3:30b-a3b-instruct-2507-q4_K_M
LLM_PROVIDER_HEAVY=anthropic         LLM_MODEL_HEAVY=claude-opus-4-7
```
Local values == `config_infra` code defaults (behaviour identical to unset → zero regression).

**ollama(local) → vLLM(prod) swap — config-only, no code change.** Prod overlay overrides, e.g.:
```yaml
LLM_PROVIDER_STANDARD: "openai_compat"
LLM_BASE_URL_STANDARD: "http://vllm.ho-agentops-infra.svc.cluster.local:8000/v1"
LLM_MODEL_STANDARD:    "Qwen/Qwen2.5-32B-Instruct"
```
`LLM_API_KEY_<TIER>` (vLLM bearer) is a CREDENTIAL → Secret/ExternalSecret (Vault `kv/agentops/llm`),
NOT the ConfigMap (secrets-architecture.md §10); optional — local ollama needs none. `config_infra`
reads it from env regardless of ConfigMap vs Secret origin.

## Bake-off harness usage (D8)

```python
from services.runtime.ai.eval.qa_scoring_bakeoff import bake_off, BakeoffCase, load_golden
from services.runtime.scoring import pharma_chat_v1

cases = [BakeoffCase(case_id="c1", text="...", intent=None), ...]
report = bake_off(pharma_chat_v1(), cases, ["standard", "heavy"],
                  golden=load_golden("path/to/golden.json"),  # deferred/optional
                  tolerance=1.0)
# report.cells: list[BakeoffCell{model_tier, model_id, case_id, intent, total, per_step, latency_s, error}]
# report.calibration: {tier: ModelCalibration{n_cases, total_mae, per_step_mae, agreement}}  (only when golden present)
```
CLI (reuses the D5 fetch connector — xlsx/pg):
```bash
PYTHONPATH=. .venv/bin/python -m services.runtime.ai.eval.qa_scoring_bakeoff \
  --input '{"source":"xlsx","conn":{"path":"<file>.xlsx"},"fields":{"id":"session_id","text":"full_conversation"}}' \
  --tiers standard,heavy --golden <golden.json optional> --out qa_bakeoff_report.json
```
**Golden schema** (deferred human labels; accepted later WITHOUT code change):
```json
{ "<case_id>": {"total": <number>, "per_step": {"<step_id>": <number>, ...}} }
```
`per_step` optional per case (total-only golden allowed). Missing golden path → raw model×case table only.

## Gitignore additions (PII — verified unstageable)

```
docs/requirements/ecom/           # real customer chat xlsx (@fpt.com emails/PII) — LOCAL input only
docs/requirements/ecom/**
*.golden.json                     # deferred human golden (keyed off real case ids)
qa_bakeoff_report*.json           # exported bake-off report (may hold real conversation ids)
```
Verified: `git check-ignore` matches the ecom xlsx + golden; `git add docs/requirements/ecom/` adds
NOTHING (ignored). `tmp/` + `tmp/.test_pg_url` already ignored. No `docs/requirements/ecom/` files are tracked.

## Exit-gate evidence

- **py_compile + ruff:** clean on `qa_scoring_bakeoff.py`, `pipeline.py`, `test_qa_scoring_bakeoff.py`.
- **Unit tests (standalone via PYTHONPATH):** `42 passed` —
  `test_qa_scoring_bakeoff.py` (12) + `test_scoring_aggregate.py` (8) + `test_scoring_llm_dispatch.py` (8) +
  `test_scoring_pipeline.py` (14). Command:
  ```bash
  export AGENTOPS_TEST_PG_URL="$(cat tmp/.test_pg_url)"
  PYTHONPATH=. .venv/bin/python -m pytest services/tests/test_qa_scoring_bakeoff.py \
    services/tests/test_scoring_aggregate.py services/tests/test_scoring_llm_dispatch.py \
    services/tests/test_scoring_pipeline.py -n0 -q
  ```
- **helm template:** both charts render all 8 tier keys (`helm template agentops-{api,worker} … -s templates/configmap.yaml | grep LLM_`).
- **config-only swap proven:** `get_llm_tier_config('standard')` picks up the vLLM overlay env
  (base_url + model) and falls back to ollama localhost when unset.
- **score_run.py deleted;** `.gitignore` covers `docs/requirements/ecom/`.

## EXACT git add list for the MR (code + docs only — NO PII, NO unrelated changes)

> The QA-scoring feature spans Stages 1–3. Stage a/b/c below = full feature MR. **Do NOT** stage the
> unrelated working-tree changes present in this repo (browser-worker Dockerfile/`browser_worker.py`,
> `bug/`, `neon-flow-app/`, `docs/presentations/`, `docs/**browser-worker**`, `docs/plans/unify-workflow*`,
> `services/tests/test_browser_worker_pool_launcher.py`, `services/tests/test_self_pod_addr_discovery.py`).
> **Never** stage `docs/requirements/ecom/**` or `tmp/**` (PII / local — gitignored).

```bash
git add \
  services/api/config.py \
  services/api/config_infra.py \
  services/runtime/ai/llm_service.py \
  services/runtime/ai/llm_errors.py \
  services/runtime/ai/llm_breaker.py \
  services/runtime/ai/llm_metrics_obs.py \
  services/runtime/ai/llm_openai_compat.py \
  services/runtime/ai/eval/qa_scoring_bakeoff.py \
  services/runtime/scoring/ \
  services/runtime/migrations/qa_scores.py \
  services/runtime/migrations/__init__.py \
  services/tests/conftest.py \
  services/tests/test_scoring_aggregate.py \
  services/tests/test_scoring_llm_dispatch.py \
  services/tests/test_scoring_pipeline.py \
  services/tests/test_qa_scoring_bakeoff.py \
  infra/helm/agentops-api/values.yaml \
  infra/helm/agentops-worker/values.yaml \
  .gitignore \
  docs/plans/conversation-qa-scoring.html \
  docs/design/conversation-qa-scoring.html \
  docs/_handoff/conversation-qa-scoring.md \
  docs/_handoff/qa-scoring-stage-1-done.md \
  docs/_handoff/qa-scoring-stage-2-done.md \
  docs/_handoff/qa-scoring-stage-3-done.md
```
(`score_run.py` deletion needs no git action — it was untracked.)

> **Security-scan note for the next step:** `services/tests/conftest.py` does `setdefault
> LLM_PROVIDER_*=anthropic` (no secret). `infra/helm/**/secret.yaml` are gitignored. `.gitignore`
> diff only ADDS ignore rules. Confirm no `docs/requirements/ecom/**` or `tmp/**` path is staged.
