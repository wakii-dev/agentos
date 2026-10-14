# QA Scoring — Stage 1 (remaining core) DONE

> Feature: generic Conversation/Document QA scoring · Plan: `docs/plans/conversation-qa-scoring.html`
> SDD: `docs/design/conversation-qa-scoring.html` · Scope delivered: **D1** (provider-agnostic LLM) + **D3** (generic `evaluate_rubric`).
> Already-done before this stage (untouched): D2 `rubric.py`, D4 `aggregate.py`.

## Files changed / created

**Backend (runtime/ai — provider dispatch)**
- `services/api/config_infra.py` — NEW `get_llm_tier_config(tier)`; `get_llm_model` now a shim over it.
- `services/api/config.py` — re-export `get_llm_tier_config` (single config surface).
- `services/runtime/ai/llm_service.py` — provider dispatch in `complete()` (+ `temperature` param, + `_invoke_anthropic` / `_invoke_openai_compat`); `complete_with_tool` handles both raw shapes. Extracted errors/breaker/metrics to keep it 480 LOC.
- `services/runtime/ai/llm_errors.py` — NEW (LLMUnavailableError, BreakerOpenError; cycle-free).
- `services/runtime/ai/llm_breaker.py` — NEW (circuit breaker; re-exported from llm_service).
- `services/runtime/ai/llm_metrics_obs.py` — NEW (invocation metrics + `_observe_call`; re-exported).
- `services/runtime/ai/llm_openai_compat.py` — NEW (OpenAI-compat provider via httpx; ollama + vLLM).

**Backend (scoring — evaluate op)**
- `services/runtime/scoring/evaluate.py` — NEW `evaluate_rubric` + `score_conversation` + `EvaluateParseError`.
- `services/runtime/scoring/__init__.py` — export evaluate API.

**Tests**
- `services/tests/test_scoring_aggregate.py` — the 8 aggregate tests (moved from /tmp/rtest).
- `services/tests/test_scoring_llm_dispatch.py` — NEW: D1 dispatch + D3 evaluate parse (8 tests).
- `services/tests/conftest.py` — `setdefault LLM_PROVIDER_{LIGHT,STANDARD,HEAVY}=anthropic` (harness parity; **zero regression**).

## Tier-config shape (exact dict)

`get_llm_tier_config(tier)` → :

```python
{"provider": "anthropic" | "openai_compat",   # dispatch key
 "base_url": "http://localhost:11434/v1",       # openai_compat only ("" for anthropic)
 "model":    "qwen3:30b-a3b-instruct-2507-q4_K_M",
 "api_key":  ""}                                # openai_compat bearer (vLLM auth); NEVER the anthropic key
```

Per-tier env overrides (deploy via helm ConfigMap, **no code change**):
`LLM_PROVIDER_<TIER>`, `LLM_BASE_URL_<TIER>`, `LLM_MODEL_<TIER>`, `LLM_API_KEY_<TIER>` (TIER ∈ LIGHT|STANDARD|HEAVY).
Local default: light+standard → `openai_compat` ollama qwen; heavy → `anthropic` claude-opus-4-7.
`LLMService.complete(..., model_tier=, temperature=, response_format=)` dispatches by the resolved provider; retry/breaker/metrics/cost/audit preserved for both.

## evaluate_rubric signature

```python
evaluate_rubric(text: str, rubric: RubricConfig, *, tier: str = "standard",
                intent: str | None = None, service=None, metadata: dict | None = None,
                max_tokens: int = 2048) -> dict
# -> {"intent": str, "per_step": {step_id: {"score": float, "evidence": str}},
#     "communication_deduction": float, "critical_pct": float, "critical_reason": str}

score_conversation(text, rubric, *, tier="standard", intent=None, service=None, metadata=None) -> ScoreResult
# = evaluate_rubric(...) then aggregate(...)  (LLM judges; aggregate() does the math)
```
Prompt + JSON schema are built ENTIRELY from the RubricConfig (generic, zero pharma text in code).

## How to run — exit gate evidence

**Unit (16 pass) + regression (61 pass)** — repo conftest is PG-only, so point at the kind cluster PG:
```bash
# one-time: port-forward kind PG (host 5433) and build a gitignored DSN (already done):
kubectl port-forward -n ho-agentops-infra pod/postgres-postgresql-0 5433:5432 &   # tmp/.test_pg_url
export AGENTOPS_TEST_PG_URL="$(cat tmp/.test_pg_url)"
PYTHONPATH=. .venv/bin/python -m pytest \
  services/tests/test_scoring_aggregate.py services/tests/test_scoring_llm_dispatch.py -n0 -q   # 16 passed
```

**E2E local (real ollama qwen → aggregate):**
```bash
curl -s localhost:11434/api/tags   # confirm qwen3:30b-a3b-instruct-2507-q4_K_M present
AGENTOPS_AI_SYNTHETIC_ONLY=false PYTHONPATH=. .venv/bin/python tmp/qa_e2e.py 1
# → intent=tu_van_mua, per-step JSON, FINAL TOTAL = 2.0 / 10  (raw 2.5, comm -0.5, critical 0%)
```
(`tmp/qa_e2e.py` is a gitignored throwaway harness reading `docs/requirements/ecom/case thực tế.xlsx`.
Stage 3 D8 formalises the eval/bake-off harness; delete this then.)

## Notes for Stage 2/3
- `evaluate_rubric` does NOT set `dataset_kind`; the M1 synthetic-only gate is a governance concern — the pipeline (Stage 2) or env decides. Locally disable with `AGENTOPS_AI_SYNTHETIC_ONLY=false`.
- Audit is best-effort (needs a PG `AGENTOPS_DB_URL`); the LLM call succeeds regardless.
- Provider swap for Stage 2's "flip qwen→anthropic without code change" test: set `LLM_PROVIDER_STANDARD=anthropic` (+ mock the anthropic client) — the same `complete()` dispatches.
- Helm ConfigMap for the tier endpoints (ollama→vLLM) is **Stage 3 / D9** — not touched here.
- PII: the case xlsx contains real customer data — keep it OUT of git (Stage 3 security scan). No conversation text or keys are committed by this stage.
