# CASAN Phase 1 — Stage 1 Done Handoff

> Branch: `casan/phase-1`
> Stage 1 spec: `docs/_handoff/casan-phase-1.md` §"Stage 1: Foundational"
> Verified at: 2026-05-23 (independent re-run of every gate item, not agent self-report)

## Summary

Stage 1 dispatched 2 parallel sub-agents (Agent A: Security & Architecture; Agent B: Architecture & Operations).
Both returned ✅. All 11 exit-gate items independently verified pass.

| Sub-agent | WS | Status |
|---|---|---|
| Agent A | WS 1.1 OWASP Agentic + LLM Top 10 | ✅ |
| Agent A | WS 1.2 CSA MAESTRO 7-layer threat model | ✅ |
| Agent B | WS 1.5 AI Delegation L0–L5 | ✅ |
| Agent B | WS 1.6 Outcome KPI dashboard | ✅ |
| Agent B | WS 1.9 6 Data Standards Audit & Gate (upgraded P1) | ✅ |
| Agent B | Cross-cutting `scripts/casan-assess.py` | ✅ |

## Exit Gate — Independent Verification

| # | Gate | Threshold | Actual | Result |
|---|---|---|---|---|
| 1 | OWASP doc H2 sections | ≥10 | 13 | ✅ |
| 2 | MAESTRO doc `Layer [1-7]` references | ≥7 | 26 | ✅ |
| 3 | `node scripts/check-agentic-controls.mjs` | exit 0 | exit 0 | ✅ |
| 4 | `DelegationLevel` enum members | =6 | 6 | ✅ |
| 5 | `test_agent_types_registry.py` | all green | 17 passed | ✅ |
| 6 | `infra/grafana/dashboards/casan-outcomes.json` | exists + valid | 11 panels | ✅ |
| 7 | Lineage POC + `AGENTOPS_LINEAGE_ENABLED=0` flag | present | stub in `check-6-data-standards.py` | ✅ |
| 8 | `pytest -m 'not real' -n auto` | all pass | 585 passed / 30 skipped | ✅ |
| 9 | `ruff check services/ scripts/` | clean | All checks passed! | ✅ |
| 10 | No new secrets / `.env` | none | none | ✅ |
| 11 | ADRs added in `docs/roadmap/decisions/` | ≥3 | 5 (0008–0012) | ✅ |

## Files Created / Modified — Grouped by WS

### WS 1.1 — OWASP Agentic Top 10 + LLM Top 10 mapping
- `docs/security/owasp-agentic-mapping.md` (416 lines, 13 H2 sections, includes "OWASP LLM Top 10 Delta" subsection)
- `scripts/check-agentic-controls.mjs` (54 lines, CI gate)
- `docs/roadmap/decisions/0008-owasp-agentic-mapping.md`

### WS 1.2 — CSA MAESTRO 7-layer threat model
- `docs/security/maestro-threat-model.md` (315 lines, 7 layers + heat map)
- `docs/roadmap/decisions/0009-maestro-threat-model.md`

### WS 1.5 — AI Delegation L0–L5
- `services/runtime/agent_types/__init__.py` (modified) — `DelegationLevel(IntEnum)`, 12 types tagged
- `services/runtime/agents/delegation_hint.py` (new) — `requires_human_approval()` for L3+
- `templates/_schema/policy-dsl.v1.json` (modified) — optional `delegation_level` field
- `services/tests/test_agent_types_registry.py` (modified) — 4 new tests, count 9→12
- `services/ui/src/components/agents/DelegationBadge.tsx` (new)
- `services/ui/src/i18n/{en,vi}.json` (modified) — `delegation.L0..L5` keys
- `docs/roadmap/decisions/0010-ai-delegation-l0-l5.md`

L-level assignments:
- L0 (observe): `fetch`, `detect`
- L1 (draft + approve): `mapping`, `narrative`
- L2 (suggest + human-decides): `reconcile`, `approval`
- L3 (auto-execute low-risk): `transform`, `report`, `action`, `notify`
- L4 (workflow with guardrails): `sentinel`, `evaluator`
- L5: unused for finance domain (CASAN deferral)

### WS 1.6 — Outcome KPI dashboard
- `infra/grafana/dashboards/casan-outcomes.json` (11 panels — Operations × 3, Business × 4, AI Cost × 3, Data Standards × 1)
- `services/runtime/migrations/phase4/casan_business_outcomes.sql` (`business_outcomes` table)
- `scripts/generate_weekly_outcome_report.py` (queries table → markdown)
- `docs/roadmap/decisions/0011-outcome-kpi-dashboard.md`

### WS 1.9 — 6 Data Standards Audit & Gate (P1)
- `scripts/check-6-data-standards.py` (Đúng/Đủ/Sạch/Sống/Thống nhất/Dùng chung; flags `--dry-run`, `--domain`, `--json-only`)
- `services/domain/_template/data_standards.yaml` (template)
- `services/domain/tax_reconciliation/data_standards.yaml` (working example)
- `docs/roadmap/decisions/0012-six-data-standards-and-lineage.md` (covers OpenLineage selection too)

### Cross-cutting — `scripts/casan-assess.py`
- `scripts/casan-assess.py` (8-axis CASAN scorer; `--target` `--floor` `--json-only`)
- `scripts/casan_assess_rubric.yaml` (8 axes × 5 indicators = 40 checks)
- `docs/governance/casan-assess-tool.md`

Stage 1 baseline: avg 4.25 / 5.0; min 2.0 (Roles & Skills — Stage 3 will fill).

## CI Gates Added

| Path | Type | Wired into CI? |
|---|---|---|
| `scripts/check-agentic-controls.mjs` | Node script (OWASP Agentic controls) | not yet wired in `.gitlab-ci.yml`; Stage 2 should add |
| `scripts/check-6-data-standards.py` | Python script (6 data standards per domain) | not yet wired; Stage 2 should add |
| `scripts/casan-assess.py` | Phase exit gate self-assessor | invoked by all phase exit gates |

## Test Count Delta

- Before Stage 1: 581 passed (per recent log) / 30 skipped
- After Stage 1: **585 passed** / 30 skipped (+4 new tests in `test_agent_types_registry.py`)

## ADRs Added

1. `docs/roadmap/decisions/0008-owasp-agentic-mapping.md`
2. `docs/roadmap/decisions/0009-maestro-threat-model.md`
3. `docs/roadmap/decisions/0010-ai-delegation-l0-l5.md`
4. `docs/roadmap/decisions/0011-outcome-kpi-dashboard.md`
5. `docs/roadmap/decisions/0012-six-data-standards-and-lineage.md`

(Continued from highest existing 0007 ✅)

## Commits on `casan/phase-1`

```
74c5e5b chore: ruff auto-fix unused imports + split E401 import line
3bb23a5 feat(casan-assess): cross-cutting CASAN self-assessment tool
3354540 feat(ws-1.9): 6 Data Standards Audit & Gate (upgraded from POC, P1)
be4a593 feat(ws-1.6): Outcome-based KPI dashboard
cefc798 feat(ws-1.5): AI Delegation L0-L5 explicit mapping
f31f15e docs(casan): add CASAN_FRT roadmap, scorecard, plans, and review docs
823fd09 docs(ws-1.2): CSA MAESTRO 7-layer threat model
1022748 docs(ws-1.1): OWASP Agentic Top 10 + LLM Top 10 gap analysis mapping
```

## Open Observations / Inputs for Stage 2

### For WS 1.3 (ISO 42001 system readiness)
- The 12 new mitigations in `owasp-agentic-mapping.md` should map to **ISO 42001 Annex A controls** in the Statement of Applicability.
- **MAESTRO residual-risk ratings** feed directly into the Risk Register entries.
- **DelegationLevel L3+** triggers a pre-prod gate that ISO maps to "human oversight of high-impact decisions" (Annex A.6).

### For WS 1.4 (Prompt injection test suite)
- Top attack vectors documented in `owasp-agentic-mapping.md` §7 (Prompt Injection — direct + indirect), §3 (Memory Poisoning — template config tampering), §4 (Cascading Hallucinations — no confidence scoring), and "OWASP LLM Top 10 Delta — D1 Training Data Extraction".
- Invariant to verify: `services/runtime/ai/llm_service.py` constructs system prompts server-side with **no user passthrough**.
- Adversarial corpus categories: 5 (direct, indirect, jailbreak, privilege escalation, memory poisoning) × ≥6 cases each = ≥30 total.

### Pre-existing items left untouched
- 9 `services/tests/test_*.py` files plus `.gitlab-ci.yml`, `pyproject.toml`, `requirements.txt`, `services/api/{app,routes_notification}.py`, `services/ui/playwright.config.ts` carry pre-existing uncommitted modifications from `feat/ui-v2-and-ai-llm-integration-2026-05-22`. NOT touched by CASAN work; left in working tree for that feature's owner to commit.
- `services/api/app.py` ruff-fix (E702 semicolon split lines 519-525) was applied in working tree but NOT committed here because the file already had unrelated pre-existing modifications. Will fold into the parent feature commit.

### Deferred to later stages
- DelegationBadge UI component created but **not wired** into `AgentCatalog.v2.tsx` — needs one-line import + render. Stage 3 UI work.
- OpenLineage activation: feature flag in place; actual Temporal activity emission is Phase 2 work.
- CI wiring of `check-agentic-controls.mjs` and `check-6-data-standards.py` into `.gitlab-ci.yml` — Stage 2 should fold in.
