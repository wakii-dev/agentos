# ADR-0010: AI Delegation L0-L5 Explicit Mapping

## Status
Accepted

## Date
2026-05-23

## Context
CASAN requires explicit AI delegation levels (L0-L5) for every agent type. AgentOps had implicit RBAC + approval + policy DSL but no formal delegation taxonomy. The 6 levels define how much autonomy an AI agent has:

- **L0**: Observe/summarize (read-only) — fetch, detect
- **L1**: Draft + human reviews all — mapping, narrative
- **L2**: Suggest + human decides — reconcile, approval
- **L3**: Execute low-risk tasks — transform, report, action, notify
- **L4**: Operate workflows with governance guardrails — sentinel, evaluator
- **L5**: Fully autonomous (not yet active for finance domain)

## Decision

1. Added `DelegationLevel(IntEnum)` with 6 members (L0-L5) to `services/runtime/agent_types/__init__.py`.
2. Extended `register_type()` to accept `delegation_level` parameter.
3. Tagged all 12 agent types (9 original + 3 new: narrative, sentinel, evaluator).
4. Added `get_delegation_level(type_id)` public API.
5. Created `services/runtime/agents/delegation_hint.py` with `requires_human_approval()` — returns True for L3+.
6. Extended `templates/_schema/policy-dsl.v1.json` with optional `delegation_level` enum field.
7. Added `DelegationBadge` React component with i18n (vi/en).

### L-level assignments rationale

| Type | Level | Rationale |
|------|-------|-----------|
| fetch | L0 | Read-only data collection |
| detect | L0 | Observation/anomaly detection, no mutation |
| mapping | L1 | AI suggests column mapping, human must review |
| narrative | L1 | AI drafts text, human reviews entirely |
| reconcile | L2 | AI proposes matches, human decides on discrepancies |
| approval | L2 | Gate node — human decision point |
| transform | L3 | Autonomous data transformation (low-risk, reversible) |
| report | L3 | Auto-generates reports (low-risk output) |
| action | L3 | External actions (with dry_run default + approval gate) |
| notify | L3 | Sends notifications autonomously |
| sentinel | L4 | Continuous monitoring with auto-remediation capability |
| evaluator | L4 | Quality evaluation of other agents' outputs |

### New agent types (gap from 9 → 12)

- **narrative**: Covers AI-generated summaries/narratives (was implicit in reconcile output)
- **sentinel**: Continuous monitoring agent (new capability for L4 operations)
- **evaluator**: Quality gate agent for LLM-as-judge / golden dataset validation

## Consequences
- All agent types now have explicit delegation level visible in UI
- Policy engine can use delegation_level for automatic approval routing
- L3+ agents trigger human approval hint by default
- L5 remains unused until governance framework matures for finance domain
