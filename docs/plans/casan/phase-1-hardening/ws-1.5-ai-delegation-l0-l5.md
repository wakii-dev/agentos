---
id: ws-1.5
phase: 1
title: AI Delegation L0–L5 Explicit Mapping
status: TODO
priority: P1
owner_agent: none
owner_human: <AIX Chief Architect>
estimated_effort: 1 FTE × 3 weeks
dependencies: []
created: 2026-05-23
updated: 2026-05-23
---

# WS-1.5 — AI Delegation L0–L5 Explicit Mapping

## Context & Why

CASAN AI Delegation Architecture (L0–L5) là **kiến trúc nguyên bản của framework** — không có ở khung trưởng thành quốc tế khác. Hiện AgentOps đã có RBAC + approval gates + policy DSL **implicit**, cần **explicit map vào L0-L5** để:

- Code rõ ràng what each agent is/isn't allowed to do
- UI hiển thị L-level cho user khi config/run agent
- Approval flow auto-trigger từ L3+
- Compliance evidence: per-agent delegation level documented
- Foundation cho future L5 activation in low-risk operations

Đây không phải compliance gap (P0) mà là **architectural clarity gap (P1)** — important for Cấp 4 score on Trục 4 (Nền tảng Công nghệ) và Trục 5 (Governance).

References:
- Roadmap: `docs/architecture/agentops-casan-roadmap-to-level-5.html` §2.1 WS 1.5
- CASAN doc: §4.4 (AI Delegation Architecture), §12.5 (Sáu mức ủy quyền AI)
- Existing: `services/runtime/agent_types/__init__.py`, `services/runtime/agents/policy_engine.py`, `services/runtime/builder_dsl.py`, `services/runtime/policy_dsl.py`, FE Builder UI

## Scope

### In scope
- Define L0–L5 enum with clear semantics in code
- Tag all 12 existing Agent Types with delegation level
- Extend Policy DSL with `delegation_level` field
- Auto-trigger approval flow for L3+ executions
- UI: display L-level badge for each agent in Builder + Run Detail
- ADR documenting framework + per-type assignment rationale

### Out of scope
- Activating L5 (high autonomy) for any production agent — explicitly out, document in ADR as "future capability"
- Changing existing approval workflow logic (just add trigger condition)
- Migrating existing workflows (backwards compatible — default level if unspecified)

## Acceptance Criteria

1. **AC-1:** `DelegationLevel` enum defined in `services/runtime/agent_types/__init__.py`
   - Values: L0_OBSERVE, L1_DRAFT, L2_PROPOSE, L3_EXECUTE_LOW_RISK, L4_OPERATE_GOVERNED, L5_AUTONOMOUS
   - Each has docstring with CASAN definition + examples
   - Verified by: `python -c "from services.runtime.agent_types import DelegationLevel; print([l.name for l in DelegationLevel])"` outputs all 6
2. **AC-2:** All 12 built-in Agent Types tagged with explicit `delegation_level`
   - transform→L3, fetch→L0, reconcile→L2, detect→L0, report→L3, approval→L1 (creates draft for human), action→L3 or L4, mapping→L1, notify→L3, governance_gate→L0, human→L1 (assistant), browser→L3
   - Verified by: `pytest services/tests/test_agent_types_registry.py::test_all_types_have_delegation_level` green
3. **AC-3:** Policy DSL extended with `delegation_level` constraint
   - Workflow can override agent default (within bounds, e.g. cannot grant L5 to a type whose max is L3)
   - Schema updated in `templates/_schema/policy-dsl.v1.json`
   - Validator catches override violations
   - Verified by: `pytest services/tests/test_phase4c_policy.py::test_delegation_level_constraint` green
4. **AC-4:** Approval flow auto-triggers for L3+
   - Executor checks effective delegation level before running step
   - If L3+ AND no explicit `requires_approval=false` override (with ADR-backed reason), inserts approval gate
   - Backwards compat: existing workflows still run without breaking
   - Verified by: `pytest services/tests/test_executor.py::test_l3_auto_approval` green; existing approval tests still green
5. **AC-5:** UI shows L-level badge
   - Builder: badge on each agent node + tooltip explaining level
   - Run Detail: badge on each step + click reveals explanation
   - Color-coded per `docs/conventions/ui-design-language.md` semantic tokens
   - Verified by: `npm run test:fe` green for new badge component tests; visual review pass
6. **AC-6:** ADR added: `docs/roadmap/decisions/00XX-ai-delegation-l0-l5.md`
   - Documents: framework, 12-agent assignments + rationale, override rules, future L5 activation criteria
   - Verified by: file exists; references CASAN doc §4.4
7. **AC-7:** i18n strings for L0-L5 in `services/ui/src/i18n/vi.json` + `en.json`
   - Verified by: `npm run check:fe` green; `vi.json` and `en.json` both contain `agent.delegation.l0` through `l5` keys

## Technical Approach

### Design summary

```python
# services/runtime/agent_types/__init__.py
class DelegationLevel(IntEnum):
    L0_OBSERVE = 0           # AI quan sát/tóm tắt, read-only
    L1_DRAFT = 1             # AI tạo bản nháp + người duyệt toàn bộ
    L2_PROPOSE = 2           # AI đề xuất + người quyết định
    L3_EXECUTE_LOW_RISK = 3  # AI tự thực thi tác vụ rủi ro thấp trong giới hạn rõ
    L4_OPERATE_GOVERNED = 4  # AI vận hành workflow có hàng rào kiểm soát
    L5_AUTONOMOUS = 5        # AI tự chủ cao trong vùng đã có governance nghiêm

@dataclass
class AgentTypeSpec:
    id: str
    # ... existing fields ...
    default_delegation_level: DelegationLevel
    max_delegation_level: DelegationLevel  # Cannot be overridden above this
```

Effective delegation:
1. Workflow can specify per-step `delegation_level` (default = type's default)
2. Validator: requested ≤ max
3. Executor: if effective ≥ L3 AND not approval-bypassed → insert approval

### Key decisions

- **IntEnum for ordering** — supports `>=` comparisons natural
- **Per-type max** — prevents `fetch` (read-only) from being upgraded to L5
- **Backwards compat** — workflows without explicit level use type default
- **L5 not active** — code supports it, but no current agent uses it; ADR documents future activation gates
- **UI semantic tokens only** — no raw colors (per `docs/conventions/frontend-architecture.md`)

### Existing code to leverage
- `services/runtime/agent_types/__init__.py` — extend `AgentTypeSpec`
- `services/runtime/agents/registry.py` — registration includes new fields
- `services/runtime/agents/policy_engine.py` — add delegation check
- `services/runtime/executor.py:?` — insert approval gate logic
- `templates/_schema/policy-dsl.v1.json` — extend schema
- `services/ui/src/components/builder/StepNode.tsx` — add badge slot
- `services/ui/src/components/RunDetail/AgentNode.tsx` — add badge slot
- `services/ui/src/lib/agentKindIcon.tsx` — model for `agentDelegationBadge.tsx`

### Patterns to follow
- BE: `docs/conventions/backend-architecture.md` §3 (Temporal activity patterns), §4 (Postgres conventions for any column add)
- FE: `docs/conventions/frontend-architecture.md` §2 (semantic tokens), §8 (i18n)
- Schema migration: idempotent, additive only (ALTER TABLE … ADD COLUMN IF NOT EXISTS)

## Files to Create / Modify

### New files
- `services/ui/src/components/foundation/DelegationBadge.tsx` (~80 lines)
- `services/ui/src/__tests__/DelegationBadge.test.tsx` (~60 lines)
- `services/tests/test_delegation_levels.py` (~150 lines)
- `docs/roadmap/decisions/00XX-ai-delegation-l0-l5.md` (~150 lines ADR)

### Modified files
- `services/runtime/agent_types/__init__.py` — add `DelegationLevel` enum + `AgentTypeSpec` fields
- `services/runtime/agents/registry.py` — register with new fields
- `services/runtime/agents/runtime.py` — propagate level through execution context
- `services/runtime/agents/policy_engine.py` — add `_check_delegation_level()` rule
- `services/runtime/executor.py:?` — auto-approval insertion for L3+
- `services/runtime/builder_dsl.py` — accept `delegation_level` field, validate ≤ max
- `services/runtime/policy_dsl.py` — accept `delegation_level` constraint
- `services/runtime/migrations*.py` — add column if needed for run_steps audit (optional)
- `templates/_schema/policy-dsl.v1.json` — schema update
- `templates/_schema/workflow-dsl.v1.json` — schema update
- `services/api/app.py:?` — expose `delegation_level` in agent type API responses
- `services/ui/src/lib/api.ts` — typed field on AgentType + Step
- `services/ui/src/components/builder/StepNode.tsx` — render badge
- `services/ui/src/components/RunDetail/AgentNode.tsx` — render badge
- `services/ui/src/components/builder/AgentConfigPanel.tsx` — allow override (within max)
- `services/ui/src/i18n/vi.json` + `en.json` — add `agent.delegation.l0`...`l5` strings
- `docs/conventions/backend-architecture.md` — add §<X> reference to ADR

## Tests Required

| Type | Location | Count | Coverage |
|---|---|---|---|
| Unit (BE) | `services/tests/test_delegation_levels.py` | ≥ 8 | Enum, spec validation, override bounds |
| Unit (BE) | `services/tests/test_agent_types_registry.py` | +1 | All 12 types tagged |
| Integration (BE) | `services/tests/test_executor.py` | +3 | L3+ auto-approval, backwards compat, override |
| Unit (FE) | `services/ui/src/__tests__/DelegationBadge.test.tsx` | ≥ 4 | All levels render, accessibility, i18n |
| Component (FE) | `services/ui/src/__tests__/StepNode.test.tsx` | +1 | Badge renders in step |
| Schema | implicit via builder validator | — | DSL schema validation |

### Specific test cases
- `test_delegation_level_enum_values` — exactly 6 levels, ordered
- `test_agent_type_max_level_enforcement` — fetch type cannot be set to L5
- `test_workflow_delegation_override_within_bounds` — passes
- `test_workflow_delegation_override_above_max_rejected` — fails validation
- `test_l0_no_approval` — read-only steps don't trigger approval
- `test_l3_auto_approval_inserted` — L3 step gets approval before execution
- `test_l3_approval_bypass_with_adr_ref` — explicit override with `requires_approval: false` + `bypass_reason_adr` works
- `test_existing_workflows_backwards_compatible` — workflows without delegation_level still execute
- `test_delegation_badge_renders_all_levels` — FE smoke test
- `test_delegation_badge_uses_semantic_tokens` — no raw color classes

## Dependencies

### Internal (other WS)
- None as prerequisite (foundational architectural work)
- **Outputs feed:** ws-2.5 (Agent Memory uses delegation level for memory write permissions), ws-2.3 (AI Builder Copilot suggests appropriate delegation level)

### External
- None new (uses existing FastAPI, Pydantic, React, Tailwind)

## Definition of Done

- [ ] All 7 acceptance criteria pass
- [ ] All 12 agent types tagged + tested
- [ ] Approval auto-trigger working + backwards compat verified
- [ ] UI badge renders correctly in Builder + Run Detail
- [ ] i18n keys added in both vi.json and en.json
- [ ] ADR added and references CASAN §4.4
- [ ] All tests green: `pytest -m "not real" -n auto` + `npm run test:fe`
- [ ] CI gates green: `ruff check services/`, `npm run check:fe`
- [ ] No raw Tailwind palette classes added (token check pass)
- [ ] PR/MR opened with AC checklist
- [ ] Reviewers: AIX Chief Architect (BE) + FE Lead (UI)
- [ ] Status = REVIEW
- [ ] Master plan row updated

## Status Log

### 2026-05-23T13:25:00+07:00 — Spec authored
- Author: koi
- Status: TODO

## Risks & Mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Backwards compat issue — existing workflows fail | M | H | Default to type default; existing workflow tests must stay green; gradual rollout with feature flag option |
| Per-type max levels controversial | M | M | Document rationale in ADR; review with AIX Architect + Domain Lead before merge |
| L5 ambiguity — current production has no L5 use case | L | L | Explicitly out-of-scope for activation; ADR documents future criteria |
| UI badge too dense / clutters Builder | M | M | Compact badge variant; tooltip for explanation on hover |
| FE i18n strings missed in 1 locale | M | L | `npm run check:fe` includes i18n parity check (existing CI gate) |

## Notes

### How to spawn agent for this spec

```
Execute spec at docs/plans/casan/phase-1-hardening/ws-1.5-ai-delegation-l0-l5.md.

Rules:
- Follow docs/plans/casan/00-conventions.md strictly.
- This WS touches BE + FE; can split into 2 sub-PRs if helpful (BE first, then FE).
- Coordinate with FE Lead on badge design before implementing.
- Branch: casan/ws-1.5-ai-delegation-l0-l5
- PR title: [CASAN ws-1.5] AI Delegation L0-L5 explicit mapping
```

### Per-type assignment rationale (draft, finalize in ADR)

| Agent Type | Default | Max | Rationale |
|---|---|---|---|
| `fetch` | L0 | L0 | Read-only by design |
| `transform` | L3 | L3 | Pure compute, no external side effects |
| `reconcile` | L2 | L3 | Output influences decisions; default propose-with-human |
| `detect` | L0 | L0 | Detection only; downstream agents act |
| `report` | L3 | L3 | Generates artifact, no system mutation |
| `approval` | L1 | L1 | Designed as human gate; meta-level |
| `action` | L3 | L4 | Performs system actions; can be governed L4 with strict policy |
| `mapping` | L1 | L2 | AI-generated mapping needs human review |
| `notify` | L3 | L3 | Send-only, idempotent |
| `governance_gate` | L0 | L0 | Read-only check |
| `human` | L1 | L1 | Wraps human work; AI assists |
| `browser` | L3 | L3 | Live automation with strict scoping |

### Future L5 activation criteria (for ADR)

Activation of L5 for any agent requires ALL of:
1. Domain has ISO 42001 system maturity ≥ 90% (proven via internal drills)
2. Use case has ≥ 3 months of L4 production data with no incidents
3. Auto-rollback + kill switch verified working
4. Outcome KPI dashboard shows quality stable
5. Explicit ADR + CAIXO sign-off
