# teach-compose-v2 — Stage 1 · t10 (T-10, R-14, D-13 + D-20)

> 2026-10-22 · agent t10 · worktree `tmp/wt-golden` (branch `feat/v3-teach-compose-golden`) · no commit

## Location (§13.1)
Harness: **Governance** (tenant switch decides the version of NEW sessions; doors follow the
session) + **Validation** (a version this image cannot compose is refused by name).
Template followed: `devices/write_approvals_standing.standing_enabled` (flag read → registry
default) and `_teams_gates` (`_tenant_flag_override` lazy read, fail-safe).

## Files changed
| File | Change |
|---|---|
| `services/runtime/ai/process_ir/version.py` | **NEW (claimed — not in the brief list, see AD-T10-1).** `COMPOSE_VERSION_KEY`, `COMPOSE_V1/V2`, `FLAG_COMPOSE_V2`, `REFUSAL_CODE="COMPOSE_VERSION_UNSUPPORTED"`, `ComposeVersionUnsupported`, `session_compose_version` (missing = v1; unknown/non-str raises), `is_v1` (never raises), `v1_compose_refusal` (chat tool-result), `compose_version_for_new_session` (override → registry default OFF; any read error ⇒ v1), `stamp_new_session(store, sid, tenant)`, `propose_v2_entry` (lazy import of D-20 `services.runtime.ai.process_ir.compose.propose_v2`; ModuleNotFoundError **of that module only** ⇒ unsupported, any other import error propagates), `v2_propose_for(session)`. 174 LOC. |
| `services/runtime/admin_flags.py` | `FlagDef("teach.compose_v2", default OFF, source "default", no env)`. Admin UI + audited `PUT /admin/tenant-flags` pick it up automatically (registry-driven). |
| `services/api/routes_teams.py` | stamp after `create_session` (new session only; re-analyze in place never restamps). Net +0 body lines; 599 = ceiling (baseline 599). |
| `services/api/_intent_chat.py` | stamp in `teach_opener` (2nd creation door). |
| `services/api/routes_teams_propose.py` | `if not compose_version.is_v1(sess): return await _propose_v2(...)` BEFORE the analysis check / map-fold / v1 composer. `_propose_v2`: `v2_propose_for` → refuse 409 `CONFIGURATION_REQUIRED` + `errors[0].code=COMPOSE_VERSION_UNSUPPORTED` + extension `compose_version`; else SSE phase_start → `asyncio.to_thread(propose_v2, sess, tenant_id=, locale=)` → phase_complete → `{"ok": True, "data": <propose_v2 result>}`. 400 LOC (= budget). |
| `services/runtime/ai/_reground_ops.py` | `reground_draft`: non-v1 draft ⇒ `{}` (never composes). |
| `services/runtime/ai/chat_worker_tools.py` | **claimed (T-9 owns it in Stage 2; no Stage-1 overlap).** `_exec_build_team`: `v1_compose_refusal(sess)` ⇒ tool error `COMPOSE_VERSION_UNSUPPORTED` before `propose_team`. 500 LOC (= budget). |
| `services/ui-v2/src/lib/adminApi.ts` | **claimed.** VN label + description for `teach.compose_v2` in `FLAG_LABELS`/`FLAG_DESCRIPTIONS` (TenantFlagsPanel lists flags from the API; without this it shows the raw key). |
| `services/tests/test_teach_compose_version.py` | **NEW**, 32 tests. |

## Contracts / shapes
- `team_sessions.data.compose_version: "v1"|"v2"`, stamped once at creation (D-20); missing = v1. Written via `store.update` (top-level JSONB merge) — no migration.
- `POST /teach/{sid}/propose` on a v2 session → body is exactly `{"ok": true, "data": propose_v2(...)}`. **T-8 must**: return the team_proposal shape (`skills`, `new_types_needed`, `orchestration`, `fold_proposals?`) and **persist** the draft itself (route does not write; the session dict is all it gets per D-20).
- Refusal: HTTP 409, `code=CONFIGURATION_REQUIRED`, `errors=[{code:"COMPOSE_VERSION_UNSUPPORTED", detail:<reason>}]`, `compose_version:<stamp>`.
- Chat `build_team` on a v2/unknown session → `({"error":"COMPOSE_VERSION_UNSUPPORTED","compose_version":..,"message_vi":..}, True)`.

## Decisions
- **AD-T10-1** version logic in a NEW `process_ir/version.py` (one shared place for the api route, the runtime re-ground and the chat tool; the brief's file list had no home that both layers can import; routes_teams.py is at its LOC ceiling). Runtime→api is a lazy import inside `stamp_new_session` only (precedent: `chat_worker_tools` → `services.api.routes_teams`).
- **AD-T10-2** refusal uses the registered `CONFIGURATION_REQUIRED` (409) with issue code `COMPOSE_VERSION_UNSUPPORTED` instead of minting a top-level code (that needs `error_registry.py` + error-contract baseline, outside scope). "Not installed" (T-8 absent) uses the same code — it IS "this image cannot compose this version".
- **AD-T10-3** v2 branch sits before the v1 analysis precondition and before `accept_map_folds` (both v1 concepts); v2 owns its preconditions.
- **AD-T10-4** unknown stamp (e.g. a newer image wrote `"v3"`) ⇒ refused at propose/chat, skipped at re-ground (re-ground never raises by design).
- Kill switch per D-13: flag only decides new sessions; open v2 drafts keep v2 (tested). OQ-8 (freeze) not built.

## Tests (real numbers, PG 5434, private template, `-n 0`)
- `test_teach_compose_version.py` **32 passed**.
- With `test_admin_tenant_flags.py`, `test_routes_teams.py`, `test_reground_ops.py`, `test_teams_conversational_entry.py`, `test_intent_chat_kinds.py`, `test_intent_chat_golden.py`, `test_routes_teams_drafts.py`, `test_routes_teams_chat.py`: **202 passed**.
- Red-when-reverted (guards neutralised one by one, cumulative): reground → 2 failed; + chat → 4; + propose → 7; + wizard stamp → 10; + chat-opener stamp → 11. All restored; re-run green.
- `ruff` clean; `eslint --quiet src/lib/adminApi.ts` clean; `secret-scan.sh` on new files CLEAN. LOC: all within budget/ceiling (see table).
- Context7: no external library API used (stdlib `importlib` only) — n/a.

## Debt (for the ledger)
- P3 · `routes_teams.py` 599/599, `routes_teams_propose.py` 400/400, `chat_worker_tools.py` 500/500: zero headroom — T-8/T-9 edits there must split first.
- P3 · refusal is `CONFIGURATION_REQUIRED` + issue code; if B wants a top-level `COMPOSE_VERSION_UNSUPPORTED` problem type, register it in `error_registry.py` + baseline.

## Requests
- **T-8**: `process_ir/compose.py::propose_v2(session, *, tenant_id, locale)` must persist (mutate_draft) and return the propose data shape above; test against `POST /propose` (route already wired; `test_propose_door_routes_v2_to_the_d20_entry_point` shows the call).
- **T-9**: chat `build_team` on a v2 session currently refuses; route it to `propose_v2`/`answer_v2` when wiring clarify; keep `v1_compose_refusal` for unknown versions.
- **T-11 / orchestrator**: user guides (`docs/guide/user-guide.html` + EN) — one line under admin "Cờ tính năng" for `teach.compose_v2` (label changed in `adminApi.ts`); FE may read `compose_version` from the draft blob.
- **T-12**: lanes with flag ON/OFF via `PUT /admin/tenant-flags {flag_key:"teach.compose_v2"}`.
