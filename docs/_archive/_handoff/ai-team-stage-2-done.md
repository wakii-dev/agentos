# AI-Native Workflow Creation — Stage 2 DONE

**Date:** 2026-05-24 | **Branch:** `feature/ai-native-workflow-creation` | **Stage:** 2 / 6

## Scope completed
- **G3 AI Team Composer** — `services/runtime/ai/team_composer.py`. `propose_team(analysis, …) -> {ok, data:{agents,new_types_needed,orchestration}, security_events}`. `submit_team_proposal` tool schema. Registry context injected per A8. All names prefixed `"An "`. Mock heuristic builds team from analysis structure (data_sources → fetch, business_rules → transform, finance → reconcile/detect, human_gates → approval, plus report + notify). Auto-routes `new_types_needed[]` to G10 review queue. Injection defense applied.
- **G4 AI Orchestration Designer** — `services/runtime/ai/orchestration_designer.py`. `design_orchestration(team_proposal, …) -> {ok, data:{dsl, graph, validation}}`. `submit_orchestration` tool schema. Cycle detection BEFORE LLM/mock path. LLM path retries once with validation errors fed back. Mock heuristic uses Kahn topo sort + parallel-group detection on identical predecessor sets.
- **G10 New Type Suggestion** — `services/runtime/agent_types/proposals.py`. JSON-file-backed review queue (path via `AGENT_TYPE_PROPOSALS_PATH` env). APIs: `propose_type / list_proposals / approve_proposal / reject_proposal`. Dedup, schema-shape validation, history audit trail, persistence round-trip.

## Files created (6)
- `services/runtime/ai/team_composer.py`
- `services/runtime/ai/orchestration_designer.py`
- `services/runtime/agent_types/proposals.py`
- `services/tests/test_team_composer.py`
- `services/tests/test_orchestration_designer.py`
- `services/tests/test_agent_type_proposals.py`

## Files modified
None (purely additive).

## Exit-gate verification
| Check | Command | Result |
|---|---|---|
| New tests | `LLM_MOCK=1 pytest services/tests/test_team_composer.py services/tests/test_orchestration_designer.py services/tests/test_agent_type_proposals.py -v` | **41 passed** |
| Full regression | `LLM_MOCK=1 pytest services/tests/ -x -q` | **1490 passed, 41 skipped, 0 failures** |
| Archetype match ratio (mock, finance) | inside `test_archetype_match_ratio_ge_80` | **1.00 (8/8) — exceeds 0.8** |
| 3 graph shapes pass `validate_dsl()` | `TestThreeShapesValidateDsl[_linear/_branching/_diamond]` | **all 3 pass** |
| Cycle in input edges | `test_cycle_returns_error` | **`ok=false, error='CYCLE_DETECTED'`** |

## DSL v2 step-kind mapping used by orchestration designer
| Archetype | Mapped step_kind | Notes |
|---|---|---|
| fetch | `fetch` | direct |
| transform | `transform` | direct |
| reconcile | `reconcile` | direct |
| detect | `transform` | `anomaly_detect` not in STEP_KINDS — fallback + warning |
| report | `report` | direct |
| approval | `approval` | direct |
| notify | `notify` | direct |
| mapping | `mapping` | direct |
| human | `approval` | maps to approval (human-decision step) |
| governance_gate | `rules` | closest semantic match |
| action | `action` | direct |
| rules | `rules` | direct |
| unknown | `transform` | fallback + warning |

This mapping is contained in `orchestration_designer.py`; if `builder_dsl.STEP_KINDS` adds `anomaly_detect` or `governance_gate` later, update the table.

## Ready for Stage 3 — Directive Parser + API Routes (G5)
APIs available downstream:
- `services.runtime.ai.team_composer.propose_team(analysis, *, mock=None) -> dict`
- `services.runtime.ai.orchestration_designer.design_orchestration(team_proposal, analysis=None, *, mock=None) -> dict`
- `services.runtime.agent_types.proposals.propose_type / list_proposals / approve_proposal / reject_proposal`

The Stage 3 directive parser (G5) needs:
- A "current graph" representation — use `data.graph` shape produced by orchestration_designer
- Undo stack — Stage 3 owns the in-memory + Temporal-history-backed implementation
- 6 directive operations (reorder, add_agent, remove_agent, update_config, add_branch, update_schedule)
