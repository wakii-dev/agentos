# AI Agentic Integration — Stage 1 (Phase 0A) DONE

> Date: 2026-05-22
> Stage: D0.1 (LLM Service) + D0.2 (Redactor)
> Verdict: ✅ Exit gate PASS

## Files created/modified

### D0.1 — LLM Service Foundation
- `services/runtime/ai/__init__.py` — package exports
- `services/runtime/ai/llm_service.py` — 270 lines, `LLMService.complete()` with retry/cache/router/breaker/metrics
- `services/runtime/agents/mapping_agent.py` — refactored: model IDs migrated (haiku-4-5/sonnet-4-6), `_call_llm` uses `LLMService` first with direct-client fallback
- `services/tests/test_llm_service.py` — 12 tests (routing, retry, fallback, cache, breaker, metrics)

### D0.2 — Redactor + RedactionPolicy
- `services/runtime/ai/redactor.py` — 237 lines, `Redactor` + `PolicyRegistry`
- `services/tests/test_redactor.py` — 13 tests (12 pass + 1 skipped due to presidio not installed)

### Documentation
- `docs/design/ai-agentic-llm-integration-sdd.html` — SDD with Stage 1 sections (Context7 results, design decisions, file changes, verification)

## API contracts

### LLMService.complete()
```python
LLMService.complete(
    *,
    feature: str,                              # 'map_columns', 'r4_anomaly', 'r5_summary', 'draft_workflow', etc.
    system_prompt: str,
    user_prompt: str,
    model_tier: str = "auto",                  # light|standard|heavy|auto
    tools: list | None = None,
    response_format: dict | None = None,
    cache_static: bool = True,
    idempotency_key: str | None = None,
    metadata: dict | None = None,              # tenant_id, run_id for audit
) -> LLMResponse
```

`LLMResponse`: `text`, `model`, `usage` (input_tokens/output_tokens/cache_read/cache_creation), `latency_ms`, `fallback`, `raw_response`.

Module-level helpers:
- `LLMService.health_check() -> bool` (HTTP HEAD with 30s cache)
- `get_invocation_stats() -> dict[(feature, model, status), int]`

### RedactionPolicy + Redactor
```python
@dataclass(frozen=True)
class RedactionPolicy:
    domain: str                       # 'finance', 'hr', 'csk'…
    feature: str                      # 'r1_nl_to_dsl', 'r2_sample', 'r4_anomaly', 'r5_summary', 'r6_approval'
    mask_identity: bool = True
    mask_sample_values: bool = False
    preserve_deidentified_amounts: bool = False
    use_presidio_ner: bool = True

class Redactor:
    def redact(payload: dict | str, policy: RedactionPolicy) -> tuple[Any, TokenMap]: ...
    def unredact(text: str, token_map: TokenMap) -> str: ...
    def validate_no_leftover_tokens(text: str) -> list[str]: ...
    def assert_no_leak(payload, original, policy) -> None: ...

# PolicyRegistry singleton
PolicyRegistry.get(domain, feature) -> RedactionPolicy   # fail-closed; raises UnknownPolicyError
```

Pre-registered finance policies (M1):
| Domain | Feature | mask_identity | mask_sample_values | preserve_amounts |
|--------|---------|---------------|---------------------|------------------|
| finance | r1_nl_to_dsl | True | False | False |
| finance | r2_sample | True | True | False |
| finance | r4_anomaly | True | False | True |
| finance | r5_summary | True | False | True |
| finance | r6_approval | True | False | True |

Token format: `«NAME_N»`, `«TAXID_N»`, `«CCCD_N»`, `«INV_N»`, `«VAL_N»`. Stable per-payload.

## Context7 versions verified

- **anthropic** SDK: 0.103.1 (latest stable). Messages API + cache_control `{"type": "ephemeral"}` per-block, structured outputs (output_config) confirmed.
- **presidio-analyzer**: NOT installed. Defense-in-depth layer skips gracefully (warning log). When installed, runs PERSON/PHONE_NUMBER/EMAIL_ADDRESS/CREDIT_CARD detection after rule-based layer.
- Model IDs pinned: `claude-haiku-4-5-20251001`, `claude-sonnet-4-6`, `claude-opus-4-7` (confirmed in SDK Model type).

## Test counts

| File | Pass | Skip | Notes |
|------|------|------|-------|
| test_mapping_agent.py | 7 | 0 | Backward compat preserved |
| test_llm_service.py | 12 | 0 | New |
| test_redactor.py | 12 | 1 | 1 skipped (presidio not installed) |
| Total Stage 1 | 31 | 1 | |

Broader runtime suite (test_executor + test_dsl + test_store + test_phase4a_registry + test_agent_types_registry + above): **65 passed, 1 skipped**.

## Exit gate verification

- [x] `services/runtime/ai/llm_service.py` exists with client/retry/cache/router/health-check
- [x] `services/runtime/ai/redactor.py` exists with RedactionPolicy registry + finance policy
- [x] `mapping_agent.py` refactored to consume `llm_service` — old tests pass (7/7)
- [x] Unit test: monkeypatched Claude — retry, fallback, model routing
- [x] Unit test: finance identity fixture (tên/MST/số HĐ) không leak ở outbound payload
- [x] Unit test: R2 sample values bị mask; R4/R5/R6 giữ amount đã de-identify
- [x] Unit test: thiếu/unknown domain policy → fail closed
- [x] Unit test: cache breakpoint chỉ bao static blocks; user_prompt KHÔNG cache
- [x] Scope completeness: D0.1 + D0.2 = ✅

## Notes for Stage 2

- `test_acceptance_e2e.py::test_full_acceptance` failing in working tree — UNRELATED to AI changes. Pre-existing in-progress refactor: `BiTransformer requires config dict. No fallback to rules.json.` (services/domain/tax_reconciliation/transformers/bi_transformer.py modified before Stage 1). Flag for separate triage; does NOT block AI integration work.
- Stage 2 (D0.3 audit + D0.4 eval slice + D0.0 dataset gate) can consume `LLMService` audit hooks via `metadata` kwarg. Tenant identity stub will be filled by D0.0 (M2 production); for M1 synthetic demo, `metadata.get('tenant_id', 'synthetic')` is acceptable.
- Presidio install recommended before M2 production (for defense-in-depth). Add to `services/requirements.txt`: `presidio-analyzer>=2.2`, `presidio-anonymizer>=2.2`.
- LangGraph still in dependency chain via mapping_agent (existing). No new dependency added in Stage 1.
