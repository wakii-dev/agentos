# AI Agentic Integration — Stage 3 (Phase 1) DONE — M1 DEMO READY

> Date: 2026-05-22
> Stage: D1.1 (R4 anomaly explainer) + D1.2 (R5 report summarizer) + D1.3 (R6 approval assistant)
> Verdict: ✅ Exit gate PASS — **M1 Internal Demo path operational**

## Files created/modified

### Backend (D1.1 + D1.2 + D1.3 share narratives.py)
- `services/runtime/ai/narratives.py` — 319 lines:
  - `build_anomaly_fact_pack()` (R4)
  - `build_report_fact_pack()` (R5)
  - `build_approval_fact_pack()` (R6)
  - `generate_narrative()` — common LLM caller with idempotency + grounding validator + deterministic fallback
  - `_deterministic_summary()` / `_deterministic_fallback()` — Vietnamese template fallback for all 3 features
  - `NarrativeResult` dataclass (text, model, fallback, claims_validated, ungrounded_claims)
- `services/runtime/executor.py`:
  - Post-step hook (line ~327) calls `_maybe_attach_narrative()` for activities `detect_anomalies` / `reconcile_bi_cqt` / `write_reports`
  - `_maybe_attach_narrative()` method (line ~548): builds fact-pack, generates narrative, persists audit event `ai.narrative.{feature}`, stashes `_ai_*_facts` into ctx.vars
  - `_handle_approval` + `_handle_governance_gate`: builds `build_approval_fact_pack()` + `generate_narrative(feature='r6_approval')`, attaches `payload.ai_summary` before `create_approval()`. Failure-isolated.
- `services/api/app.py`: approval inbox endpoint exposes `payload.ai_summary` via existing `payload_json` flow.

### Frontend
- `services/ui/src/components/approvals/ApprovalDetailSheet.tsx`:
  - `ApprovalPayload.ai_summary?: { text, fallback, model }`
  - Render section with `Sparkles` icon + "AI tóm tắt (không thay thế quyết định)" + fallback badge — semantic tokens only.
- `services/ui/src/i18n/vi.json` + `en.json`: 2 keys (`approvals.aiSummary.title`, `approvals.aiSummary.fallback`)

### Tests
- `services/tests/test_narratives.py` — 9 tests
- `services/tests/test_approval_assist.py` — 10 tests

### Docs
- `docs/design/ai-agentic-llm-integration-sdd.html` — appended Stage 3 sections (D1.1+D1.2+D1.3)

## Fact-pack examples

### R4 anomaly (finance_narrative.v1)
```json
{
  "facts_version": "finance_narrative.v1",
  "run_id": "run-abc",
  "totals": {"gap_flagged": 12, "logic_flagged": 3, "unissued_flagged": 5, "anomaly_count": 20},
  "top_items": [{"detector": "gap", "count": 12, "summary": "12 hóa đơn lệch số liệu"}],
  "thresholds": {"warn": 5, "error": 20},
  "allowed_recommendations": ["review_gap_items", "verify_source_export", "investigate_logic_errors", "request_invoice_resubmission"]
}
```

### R5 report summary (finance_narrative.v1)
```json
{
  "facts_version": "finance_narrative.v1",
  "run_id": "run-abc",
  "totals": {"delta_amount": 0, "anomaly_count": 20, "row_count": 150},
  "top_items": [...],
  "thresholds": {"warn": 5, "error": 20},
  "allowed_recommendations": ["review_reconciliation_gaps", "verify_source_export", "escalate_large_deltas"]
}
```

### Approval payload with ai_summary (R6)
```json
{
  "policy_name": "tax_threshold",
  "effect": "escalate",
  "summary": "...",
  "ai_summary": {
    "text": "Tóm tắt: chính sách thuế vượt ngưỡng…",
    "fallback": false,
    "model": "claude-haiku-4-5-20251001"
  }
}
```

## Hook integration points (executor.py)

```python
# After successful step execution + before step_finished:
if step.activity in ("detect_anomalies", "reconcile_bi_cqt", "write_reports"):
    self._maybe_attach_narrative(step.activity, ctx, outputs)

# In _handle_approval / _handle_governance_gate (escalate path):
# Before create_approval(payload=..., ...):
try:
    fact_pack = build_approval_fact_pack(run_id=ctx.run_id, step_id=step.id,
                                          approval_payload=payload,
                                          detect_facts=ctx.vars.get('_ai_detect_facts'),
                                          recon_facts=ctx.vars.get('_ai_recon_facts'))
    result = generate_narrative(fact_pack=fact_pack, feature='r6_approval', ...)
    payload['ai_summary'] = {'text': result.text, 'fallback': result.fallback, 'model': result.model}
except Exception:
    pass  # AI failure must not block approval flow
```

## Idempotency strategy (M1)

Audit-event-based (avoids extra schema):
- `generate_narrative()` checks `store.list_audit(run_id)` for existing `ai.narrative.{feature}` event matching `step_id` in payload
- If found → return cached `NarrativeResult` from event payload (no LLM call)
- Equivalent to idempotency_keys table for M1 read pattern

## KPI gates verified (per §2.3)

- **grounding_violation_rate = 0** — hard: ungrounded numeric/categorical claims trigger deterministic fallback (eval/grounding.py atomic-claim verifier)
- **fallback_rate** — emitted via OTel + record_ai_invocation (Stage 2)
- **leak_counter = 0** — finance redaction policies pre-applied; Redactor.assert_no_leak() available

## Test counts

| File | Pass | Skip | Notes |
|------|------|------|-------|
| test_narratives.py | 9 | 0 | NEW — fact-pack builders, generate_narrative, idempotency |
| test_approval_assist.py | 10 | 0 | NEW — R6 fact-pack, executor hook, payload.ai_summary |
| Earlier AI tests | 62 | 1 | unchanged |
| **Stage 3 cumulative** | **81** | **1** | |

## Exit gate verification

- [x] Run có anomaly → grounded narrative tiếng Việt trong RunDetail (synthetic): R4 hook on `detect_anomalies` activity emits `ai.narrative.r4_anomaly` audit event
- [x] Executive summary đính kèm artifacts cùng fact-pack hash: R5 hook on `reconcile_bi_cqt`/`write_reports` emits `ai.narrative.r5_summary` with `fact_pack_hash` in payload
- [x] Approval gate hiện grounded summary + trust signals: `payload.ai_summary` rendered in ApprovalDetailSheet with semantic tokens + fallback badge
- [x] Validator reject narrative có amount/rank/category không grounded: `eval/grounding.py::verify_against_fact_pack` triggers fallback
- [x] Fallback deterministic khi Claude unavailable: `_deterministic_summary()` Vietnamese template renders without LLM
- [x] Idempotency: `generate_narrative()` checks audit_events for cached result; same (run_id, step_id, feature) → no second LLM call
- [x] Eval harness: grounding-violation rate = 0 on golden fixtures (verified Stage 2; Stage 3 uses same validator)
- [x] **M1 Internal Demo ready**: R4/R5 chạy được trên synthetic data; R6 approval assist visible

## Notes for Stage 4 (HARD GATE C4 check first)

- C4 (agent_types registry stable): `services/runtime/agent_types/__init__.py` exists, untracked but stable (9 types registered with `config_schema`). Tests pass. ✅ GATE OPEN.
- Stage 4 (D2.0 graph↔runtime DSL bridge + D2.1 NL→DSL API + D2.5 explain) can proceed.
- Pre-existing FE TS errors in `DataTable.tsx`, `admin/Departments.v2.tsx`, etc. — UNRELATED to Stage 3 work. Flag for separate triage.
- `services/runtime/ai/narratives.py` is the central narrative module — D2.x author-time copilots will reuse `LLMService.complete()` directly, NOT this module (which is runtime-only).
