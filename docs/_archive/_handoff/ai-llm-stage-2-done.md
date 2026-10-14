# AI Agentic Integration — Stage 2 (Phase 0B) DONE

> Date: 2026-05-22
> Stage: D0.3 (Audit + OTel) + D0.4 slice (Eval harness) + D0.0 slice (Dataset gate)
> Verdict: ✅ Exit gate PASS

## Files created

### D0.3 — Audit + Observability
- `services/runtime/migrations_ai.py` — `ai_invocations` DDL (Postgres + SQLite, idempotent)
- `services/runtime/ai/audit.py` — `record_ai_invocation()` persists to DB + emits OTel GenAI span attributes; failure-safe (try/except, never crashes LLM call)
- `services/runtime/ai/dataset_gate.py` — `verify_synthetic_dataset()` enforces `AGENTOPS_AI_SYNTHETIC_ONLY=true` for M1
- `services/tests/test_ai_audit.py` — 5 tests
- `services/tests/test_dataset_gate.py` — 7 tests

### D0.4 — Eval Harness (slice)
- `services/runtime/ai/eval/__init__.py` + `harness.py` + `grounding.py` + `finance_validators.py` + `run_corpus.py` + `__main__.py`
- `services/tests/eval_corpus/finance/r4_anomaly_cases.json` — 5 R4 cases (4 golden + 1 fabricated)
- `services/tests/eval_corpus/finance/r5_summary_cases.json` — 6 R5 cases (5 golden + 1 fabricated)
- `services/tests/test_eval_harness.py` — 19 tests

## Files modified
- `services/runtime/ai/llm_service.py` — Wire `dataset_gate.verify_synthetic_dataset()` at start of `complete()`; wire `record_ai_invocation()` after success/failure paths
- `services/runtime/ai/__init__.py` — Export `DatasetGateError`
- `services/runtime/migrations.py` — Wire `apply_ai_pg`/`apply_ai_sqlite` into store migrations
- `services/runtime/test_store.py` — Apply AI migration in TestStore.__init__
- `services/tests/conftest.py` — Set `AGENTOPS_AI_SYNTHETIC_ONLY=false` default for non-AI tests
- `docs/design/ai-agentic-llm-integration-sdd.html` — Appended D0.3 + D0.4 sections

## Schema: `ai_invocations`

```sql
CREATE TABLE IF NOT EXISTS ai_invocations (
    invocation_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL DEFAULT 'synthetic',
    domain TEXT,
    actor TEXT,
    feature TEXT NOT NULL,
    model TEXT NOT NULL,
    model_tier TEXT,
    input_tokens INT, output_tokens INT,
    cache_read_tokens INT, cache_creation_tokens INT,
    latency_ms INT,
    status TEXT NOT NULL,           -- success|failure|fallback|circuit_open|rate_limited
    error_code TEXT,
    fallback BOOLEAN DEFAULT FALSE,
    redaction_policy_key TEXT,      -- 'finance/r5_summary' etc.
    redaction_applied BOOLEAN,
    idempotency_key TEXT,
    run_id TEXT, template_id TEXT,
    request_hash TEXT, response_hash TEXT,
    created_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX idx_ai_inv_tenant_feat ON ai_invocations(tenant_id, feature, created_at);
CREATE INDEX idx_ai_inv_run ON ai_invocations(run_id);
CREATE UNIQUE INDEX idx_ai_inv_idempotency ON ai_invocations(idempotency_key) WHERE idempotency_key IS NOT NULL;
```

## ADR — Q8 RESOLVED

**Decision:** New `ai_invocations` table, separate from `agent_invocations`.

**Rationale:**
- AI-specific columns (tokens, cache_read/creation, latency_ms, model_tier, redaction_policy_key, request_hash) don't belong in agent execution table
- Different retention class (cost telemetry → 90d; agent_invocations is audit_7y)
- Cost analysis queries scan AI-only data — index sharing with full agent execution would be wasteful
- Mixing dilutes invariants for both tables

## OTel GenAI conventions

Per LLM call, `audit.record_ai_invocation()` emits:
- `gen_ai.system = "anthropic"`
- `gen_ai.operation.name = "chat"`
- `gen_ai.request.model`, `gen_ai.response.model`
- `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`

(Pin: `opentelemetry-semantic-conventions==0.63b0` is current in venv; experimental.)

## Dataset gate behavior

| Mode | `AGENTOPS_AI_SYNTHETIC_ONLY` | `metadata.dataset_kind` | Result |
|------|-----|------|--------|
| M1 | `true` (default) | `'synthetic'` or `'demo'` | OK |
| M1 | `true` | `'production'` or missing | `DatasetGateError` (fail closed) |
| M2 | `false` | any | OK (D0.0 tenant resolver handles) |

## Eval harness API

```python
class EvalCase:
    case_id: str; domain: str; feature: str
    input_payload: dict; expected: dict; fact_pack: dict | None

class EvalResult:
    case_id: str; passed: bool; grounding_violation: bool; schema_violation: bool
    score: float; actual: dict | None; errors: list[str]

class EvalHarness:
    def add_case(case): ...
    def add_validator(feature, validator): ...
    def run(llm_caller) -> list[EvalResult]: ...
    def summary(results) -> {total, passed, failed, grounding_violation_rate, schema_violation_rate, avg_score}

# CI runner
python -m services.runtime.ai.eval.run_corpus --domain finance --feature r5_summary --mock
# Exit 0 if grounding_violation_rate == 0 AND passed/total >= 0.8, else 1
```

## KPI gates

| KPI | Threshold | Type |
|-----|-----------|------|
| `grounding_violation_rate` | == 0 | **Hard gate** (any violation blocks) |
| `passed / total` | >= 0.8 | Soft gate |
| `schema_violation_rate` | == 0 | Hard gate (R1/R2 — M2 scope) |

Verified: fabricated R5 case (`finance_r5_006_fabricated`) correctly fails with `grounding_violation=True` + 3 ungrounded numeric claims caught.

## Test counts

| File | Pass | Skip | Notes |
|------|------|------|-------|
| test_ai_audit.py | 5 | 0 | NEW — DB row, OTel attrs, audit-failure-safe |
| test_dataset_gate.py | 7 | 0 | NEW — M1 enforcement |
| test_eval_harness.py | 19 | 0 | NEW — harness, claims, grounding, R4/R5 corpus |
| test_llm_service.py | 12 | 0 | unchanged |
| test_redactor.py | 12 | 1 | unchanged (presidio skip) |
| test_mapping_agent.py | 7 | 0 | unchanged |
| **Stage 2 total** | **62** | **1** | |

Stage 1+2 combined: **62 passed, 1 skipped** for AI scope tests.

## Exit gate verification

- [x] Migration script tạo `ai_invocations` table (idempotent, IF NOT EXISTS, both Postgres + SQLite)
- [x] Mỗi `llm_service.complete()` call tự ghi audit record (test verify)
- [x] Eval harness runner chạy được với fixture → output accuracy/grounding-violation rate
- [x] Dataset gate: synthetic-only flag enforced (test verify)
- [x] OTel trace attributes conform GenAI semantic conventions
- [x] Scope completeness: D0.3 + D0.4 slice + D0.0 slice = ✅

## Notes for Stage 3

- LLMService now records every call — Stage 3 (D1.1/D1.2/D1.3 runtime narratives) can read AI invocation history per (run_id, feature) for idempotency check via `idempotency_keys` table.
- Dataset gate enforces synthetic-only for M1 demo: R4/R5/R6 hooks must pass `metadata={'dataset_kind': 'synthetic', 'tenant_id': ..., 'run_id': ...}` to LLMService.complete().
- Eval harness ready — Stage 3 hooks should be tested via the existing R4/R5 corpus + finance_narrative_validator.
- OTel attrs available — Stage 6 senior review can verify GenAI conformance via InMemorySpanExporter.
- D0.5 (control plane / agent identity) is M2; defer.
