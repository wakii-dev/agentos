# kb-doc-faq-lifecycle v2 — Stage S7 · Agent C · T-15 done (kill switch backend)

> Spec `docs/specs/kb-doc-faq-lifecycle.html` v2 (R-40, D-18, OQ-9) · reads S6-A / S6-B handoffs.
> Branch `feat/kb-doc-faq-lifecycle`, worktree `tmp/wt-kb-lifecycle`. **Not committed.** New files `git add -N`.

## Location (rules §13.1)
Harness: **Governance** (one policy gate in front of the KB answer) + **Observability** (log, audit, metrics).
Template: `kb_shorthand_store._audit` (audit row in the write's transaction), `routes_kb_lifecycle_admin` (kb.admin read /
kb.config write, `{error, message_vi}` envelope), `_kb_faq_http.stale_version` (409 shape reused as-is),
`kb_conversation_page` (opaque cursor), `test_guard_surfaces` (channel contract test).

## Files changed
| File | Change |
|---|---|
| `services/runtime/knowledge/kb_chat_switch.py` | **new** (401 LOC) — ONE reader/writer of `kb_chat_switch` + `kb_chat_switch_log`; `answering_state` (fail-closed, never raises), `turn_off` / `turn_on` / `update_message` (row_version, log + `audit_events` in one transaction), `list_log` (cursor), `seed_tenant`, `KB_ANSWER_CHANNELS` registry |
| `services/api/routes_kb_chat_switch.py` | **new** (134 LOC) — 6 routes below |
| `services/api/routes_kb_chat.py` | `router.include_router(routes_kb_chat_switch.router)` at the bottom (same trick as `routes_kb_faq` → lifecycle admin) ⇒ **no app.py line needed** |
| `services/runtime/ai/kb_answer.py` | `run_kb_turn(..., surface="portal")`; cascade wrapped `recording(shielding(stages.kill_switch_gate(turn, _turn_body(...), surface=...)))` — gate is the FIRST step, before guard (also in mock mode), cache, T1, T2. 499 LOC |
| `services/runtime/ai/kb_answer_stages.py` | `TIER_PAUSED="paused"`, `kill_switch_gate()` (paused `done` frame, assistant row with `verdict NULL`, `tier='paused'`, `message_id` withheld) |
| `services/runtime/ai/surface_cowork.py` | `_kb_answer` passes `surface="cowork"`, folds `contact` into the reply on `paused`; `run_turn` returns the notice as plain text on `paused` (not a `held/verify_failed` card) |
| `services/runtime/ai/eval/kb_golden_synth.py` | `run_kb_turn(..., surface="eval")` (kept at 500 LOC) |
| `services/runtime/ai/eval/kb_golden_switch.py` | **new** (50 LOC) — `assert_answering()` pre-flight via `GET /kb/chat-switch/notice`, `ChatbotPaused` |
| `services/runtime/ai/eval/kb_golden_run.py` | `execute(..., preflight=False)`; CLI `main` passes `preflight=True`, catches `ChatbotPaused` → `ERROR: …` + exit 2. Two docstrings/comments condensed to stay at 500 LOC |
| `services/runtime/ai/eval/kb_faq_golden_run.py` | golden category POST sends `owner_department_slug: EVAL_DEPARTMENT` (S6-A downstream red #6) |
| `services/runtime/ai/metrics.py` | appended `KB_CHAT_SWITCH_STATE` gauge `agentos_kb_chat_switch_state{tenant}`, `KB_CHAT_PAUSED_TURNS` `agentos_kb_chat_paused_turns_total{surface}` (portal/cowork/eval/other), `KB_CHAT_SWITCH_ERRORS` `agentos_kb_chat_switch_errors_total{reason}` (missing_row/read_failed) |
| `services/tests/test_kb_chat_switch.py` | **new**, 18 cases (store + routes) |
| `services/tests/test_kb_chat_switch_channels.py` | **new**, 10 cases (static contract + every channel + fail-closed + no-cache) |
| `services/tests/test_kb_golden_switch.py` | **new**, 5 cases (pre-flight + CLI exit 2) |

## Channel audit (every KB-answering path) — result
Grepped `services/` + `apps/` (tests excluded) for `run_kb_turn(`, `knowledge_search(`, `KnowledgeRetriever(`, `find_faq(`, `find_faq_for_turn(`:
| Module | Class | Note |
|---|---|---|
| `api/routes_kb_chat` | channel `portal` | `POST /kb/chat`; intent-card picks (`_intent_chat.portal_turn` returns `None` for `kb:*`) ride this same call |
| `runtime/ai/surface_cowork` | channel `cowork` | Cowork `POST /chat` → `run_turn` → `_kb_answer` → `run_kb_turn` |
| `runtime/ai/eval/kb_golden_synth` | channel `eval` | synthetic golden on a test DB |
| `kb_answer`, `kb_answer_stages`, `kb_answer_router`, `kb_formulations`, `kb_faq_grounding` | inside the gateway | only reached after the gate |
| `knowledge/search_tool` | not a chat answer | the `knowledge.search` tool itself (registry/MCP retrieval tool for workers) — see Open item 1 |
| `api/_builder_v3_helpers` | not a chat answer | workflow-builder citations (`builder_v3.assist`) |
| `runtime/ai/eval/run_retrieval_eval` | not a chat answer | offline recall eval |
**Teams / FPT Chat:** no KB path exists. `routes_teams_chat` / `chat_worker*` are the *team-building wizard* chat (no KB retrieval/FAQ call); `services/integrations/fptchat/client.py` is outbound-only (`send_message`/`send_photo`); `/intent/route` only routes (no answer). Nothing to re-route. The contract test turns red the day one appears.

## API (S8: OpenAPI + `lib/kbChatSwitchApi.ts`) — no `/api` prefix, `default_response_class=KbJSONResponse`
`SwitchState` (JSON): `{state: "on"|"off", message: string, contact: string, reason: string|null, changed_by: string|null, changed_at: string(ISO-8601)|null, row_version: int (0 = no row yet), seeded: bool}` (no `tenant_id`, R-21).

| Method · Path | Perm | Request | 200 response | Errors |
|---|---|---|---|---|
| `GET /kb/chat-switch` | kb.admin | — | `SwitchState` | 401/403 |
| `GET /kb/chat-switch/notice` | kb.read | — | `{state, message, contact}` (fail-closed: unreadable/missing ⇒ `state:"off"` + default notice) | 401/403 |
| `POST /kb/chat-switch/off` | kb.config | `{reason: string(≤500), confirm: bool, row_version: int≥0}` | `SwitchState` | 422 `VALIDATION_ERROR` `fields.reason`/`fields.confirm`/`fields.row_version` · 409 `STALE_VERSION` `{edited_by, updated_at, current_row_version, code}` · 409 `INVALID_TRANSITION` `{state}` (already off) · 403 |
| `POST /kb/chat-switch/on` | kb.config | `{note?: string(≤500)\|null, row_version: int≥0}` | `SwitchState` | 422 (`row_version`) · 409 `STALE_VERSION` · 409 `INVALID_TRANSITION` (already on) · 403 |
| `PUT /kb/chat-switch/message` | kb.config | `{message: string(≤2000, non-blank), contact: string(≤500), row_version: int≥0}` | `SwitchState` (state unchanged) | 422 `fields.message` · 409 `STALE_VERSION` · 409 `SWITCH_NOT_INITIALISED` (tenant without a row) · 403 |
| `GET /kb/chat-switch/log?limit=50&cursor=` | kb.admin | limit clamped 1…200 | `{entries: [{id:int, action:"off"\|"on"\|"message", actor, created_at, reason: string\|null, note: string\|null}], next_cursor: string\|null, has_more: bool}` newest first | 400 `INVALID_CURSOR` / `OFFSET_PAGINATION_UNSUPPORTED` |
Every error body: `{"detail": {"error": CODE, "message_vi": …, …}}` (FastAPI `HTTPException`, same as siblings). Audit `event_type`: `kb.chat_switch.off|on|message` (payload: reason/note/message+contact + previous `row_version`).

**SSE / `done` frame (contract change for S8):** a paused turn emits ONE `done` (no delta/tool_call): `verdict: "paused"` (new enum value), `tier: "paused"`, `reply` = notice, `contact` = switch contact, `message_id: null`, `citations/scope_options/clarify_options: []`, `scope/intent/standalone_question: null`. FE must render `reply` + `contact` and offer no 👍/👎.
DB: user row `outcome='paused'`; assistant row `verdict NULL`, `tier 'paused'`, content = notice. No `kb_unanswered` row, no cache write, no model call, not counted by `record_answer`.

## Lines needed elsewhere (not my files)
1. **New tenant seed (D-18)** — `services/runtime/tenant_registry.py::_PgTenantStore.insert`, inside the `with conn.cursor()` block right after the tenants INSERT, when `inserted == 1`:
   `from services.runtime.knowledge.kb_chat_switch import seed_tenant` … `seed_tenant(conn, row["slug"])` (before `conn.commit()`).
   Until then a tenant created after boot is **paused (fail-closed)** until the next boot (T-13 probe seeds it) or until an admin presses "Bật" (`POST /on` with `row_version: 0` creates the row).
2. `app.py`: **nothing** (router mounted under `routes_kb_chat.router`).
3. S8: contracts for the 6 routes + `paused` in the `done.verdict` enum and `kb_message.outcome` enum; `test_kb_openapi_route_coverage` is red until then (it also lists B/D routes).
4. Runbook (R-53, orchestrator): after reset check `GET /kb/chat-switch` → `state: on` for each tenant; `kb_golden_run` now exits 2 with a clear message if any asked tenant is paused.

## Tests (PG :5434, mutex, `-n 0`)
- New: `test_kb_chat_switch.py` 18 + `test_kb_chat_switch_channels.py` 10 + `test_kb_golden_switch.py` 5 = **33 passed**.
- Affected sweep (cascade, routes, intent routes, cowork, guard surfaces, golden runner/synth/release-check, outcome, infra outcome, progressive, error-contract inventory, schema v2, …, 45 files): **820 passed, 3 failed**:
  - `test_kb_openapi_route_coverage` ×2 — new routes not yet in `agentos-core.yaml` (S8; also lists S7-B `/kb/documents/duplicate-check` and S7-D synonym-set routes).
  - `test_guard_surfaces::test_input_only_surfaces_make_no_model_call[intent]` — `intent/slot_model` calls `LLMService`; neither file is changed on this branch (`git diff HEAD` empty for `services/runtime/intent/` + the test) ⇒ not caused here. **Not verified on a clean worktree** → orchestrator to baseline/ledger.
- Red-when-reverted, verified: gate replaced by pass-through + `answering` made fail-open ⇒ 9 of 28 switch tests red.
- `ruff check` (14 changed files): All checks passed. `lint-guardrails.sh --staged` on a throwaway index with exactly these 14 files: **ALL CLEAN**.
- Test-DB hygiene: an early version of the channel tests used `pg_conn` (which skips the app-store rebinding) so `kb_connection` writes hit the per-worker DB `agentos_flip_f89eb88a_master` and left `fptshop` OFF there; I restored it (switch row to seed state, removed the 7 log + 7 audit rows) and the tests now use a `kb_connection` fixture. Verified after the final run: all 3 tenants `on`, log empty.

## Autonomous decisions
1. **`GET /kb/chat-switch/notice` (kb.read)** added beside the spec's 5 routes: the employee chat and the golden pre-flight need the notice/state without kb.admin. Returns no actor/reason.
2. Gate placed in `run_kb_turn` (wraps `_turn_body`), **before the guard and regardless of mock mode**; the Portal/Cowork **intent gateway still runs first** for `intent.route` users (it routes workflows, which the KB switch does not stop) — so its guard/intent calls still happen on a paused tenant; only KB answers are blocked. If B wants "no model call at all" on Portal while paused, the gate must also sit before `portal_turn` — Open item 2.
3. `paused` is a `done` **verdict** (drives `kb_message.outcome` via `recording`) but NOT written to `kb_message.verdict` (its CHECK has no `paused`; T-13 only widened outcome) — assistant row `verdict NULL` keeps it out of every verdict statistic (funnel query filters `verdict IS NOT NULL`).
4. Off when already off / on when already on ⇒ 409 `INVALID_TRANSITION` (a stale screen gets STALE_VERSION first).
5. Unseeded tenant: reads `off, seeded:false, row_version:0`; `on`/`off` with `row_version 0` creates the row; `message` edit refused 409 `SWITCH_NOT_INITIALISED` (an edit must not silently enable).
6. Caps: reason/note ≤ 500 (DB CHECK), message ≤ 2000, contact ≤ 500 (DB has none).
7. Cowork shows the notice (+ contact on a new line) as plain text, not a `held` card (the card's `reason` enum has no `paused`; contract unchanged).

## Open items
1. **MCP `knowledge.search` tool** stays usable while the chatbot is paused (it returns passages to workers / MCP clients, not chat answers). Declared as "not a chat answer" in the contract test; B to confirm whether the kill switch should also cover it.
2. Intent gateway before the KB gate on Portal/Cowork (decision 2).
3. A reopened transcript lists the paused assistant row with its `message_id`, so the feedback route would accept a 👍/👎 on it (the live frame withholds the id). Low impact; P3 for the ledger or S9 FE (hide feedback when `tier === "paused"`).
4. `tenant_registry` seed hook (line 1 above).
