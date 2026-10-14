# AI-Native Workflow Creation — Stage 3 DONE

**Date:** 2026-05-24 | **Branch:** `feature/ai-native-workflow-creation` | **Stage:** 3 / 6

## Scope completed
- **G5 Directive Parser** — `services/runtime/ai/directive_parser.py`. Public `parse_directive(directive, current_graph, *, scope, agent_id, tenant_id, session_id, llm, mock) -> dict`. Tool schema `submit_changes` per §3 prompt-engineering. All 6 op types: reorder, add_agent, remove_agent, update_config, add_branch, update_schedule. Mock heuristic + LLM path. Suggestion chips (A3) always populated. Injection defense applied to user directive text.
- **Directive Engine** — `services/runtime/ai/directive_engine.py`. Pure helpers: `apply_operations`, `validate_graph`, `compute_preview`. Cycle detection + missing-node detection. Preview is non-mutating.
- **Directive History (Undo Stack)** — `services/runtime/ai/directive_history.py`. Two-phase: `record` → `approve | reject | undo`. Per-session isolation. Force flag for non-most-recent undo. `_persistence_callback` hook for Temporal backing (B2 TODO).
- **API Routes** — `services/api/routes_teams.py`. 8 endpoints (`/api/v1/teams/...`):
  1. `POST /from-requirement` — multipart upload, calls parse_document + analyze_requirement
  2. `POST /{session_id}/propose` — calls propose_team + design_orchestration
  3. `POST /{session_id}/directive` — parse_directive + record pending
  4. `POST /{session_id}/directive/approve` — applies preview as current_graph
  5. `POST /{session_id}/directive/undo` — reverts via DirectiveHistory.undo
  6. `POST /{session_id}/trial` — STUB (Stage 5 owns real impl)
  7. `POST /{session_id}/activate` — STUB (Stage 5 owns real impl)
  8. `GET /{session_id}/stream` — SSE event stream via existing `sse_bus`
- **Session Store** — `services/api/teams_session_store.py`. Thread-safe in-memory; optional JSON persist via `TEAMS_SESSION_STORE_PATH`.
- **Storage** — local FS fallback at `/tmp/agentops/{tenant_id}/requirements/{session_id}/` (configurable via `TEAMS_UPLOAD_DIR`). MinIO swap path documented (B1 path convention preserved).
- **Rate Limiting (B4)** — added `check_tenant_limit(tenant_id, key, limit, window_seconds)` in routes module (in-memory). Enforces 20 sessions/hr, 100 directives/session, 50 uploads/day.
- **App registration** — additive 3-line edit in `services/api/app.py`.

## Files created (9)
- `services/runtime/ai/directive_parser.py`
- `services/runtime/ai/directive_engine.py`
- `services/runtime/ai/directive_history.py`
- `services/api/routes_teams.py`
- `services/api/teams_session_store.py`
- `services/tests/test_directive_parser.py`
- `services/tests/test_directive_engine.py`
- `services/tests/test_directive_history.py`
- `services/tests/test_routes_teams.py`

## Files modified (1)
- `services/api/app.py` — append router include (3 lines, additive)

## Exit-gate verification
| Check | Command | Result |
|---|---|---|
| New tests | `LLM_MOCK=1 pytest test_directive_parser test_directive_engine test_directive_history test_routes_teams -v` | **52 passed** in 0.96s |
| Full regression | `LLM_MOCK=1 pytest services/tests/ -x -q` | **1542 passed, 41 skipped, 0 failures** |
| 6 directive types | reorder/add/remove/update_config/add_branch/update_schedule | all pass via dedicated test classes |
| Latency `<2s` | `TestLatency::test_mock_mode_under_2s` (10 calls in 0.15s) | pass |
| Cross-tenant blocked | `TestCrossTenant::test_tenant_a_cannot_access_tenant_b_session` | pass |
| Rate limit | `TestRateLimiting::test_21st_session_returns_429` | pass |
| Full chain | `TestFullChain::test_upload_propose_directive_approve_undo` | pass |

## Known stubs (owned by Stage 5)
- `POST /trial` returns synthesized "all pass" results — needs `sample_data_generator.py`
- `POST /activate` returns a uuid + `status='active'` without creating real Temporal schedule — needs schedule + RBAC integration

These are intentional; Stage 5 will replace them.

## Ready for Stage 4 — UI: TeamCreation page + DirectivePanel + AgentProfilePanel (G5 frontend, G6)
APIs available downstream:
- `POST/GET /api/v1/teams/...` (8 endpoints)
- Session state available via `services.api.teams_session_store`
- SSE bus emits `phase_start / progress / phase_complete / error` events keyed by `session_id`
