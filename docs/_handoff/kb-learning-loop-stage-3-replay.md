# kb-learning-loop — stage 3 · replay (T-3: R-3 backend) done

> Spec: `docs/specs/kb-learning-loop.html` (R-3, OQ-1..3) · Owner: KhoiPD@fpt.com · 2026-10-29
> Harness components: 3 Validation (deterministic expectation per real question), 4 Security
> (replay identity, redacted-only storage), 6 Observability (runs, pass rate, delta),
> 7 Orchestration (daily KB job step). Reads: `-stage-2-done.md`, `-stage-2-diag.md`.

## What changed

| File | Change |
|---|---|
| `services/runtime/migrations/kb_regression.py` | NEW — `kb_regression_case` (redacted question, `expected_kind` ∈ answer_from_document/ask_back/refuse_correctly, `expected_document_id` FK nullable, `source_unanswered_id` FK ON DELETE SET NULL, `source_group` + `category_id` snapshots, `status` active/retired soft delete, created_by/at, retired_by/at; one ACTIVE case per source row), `kb_regression_run` (trigger nightly/manual, day, status queued/running/completed/stopped/failed, cap, counters, stop_reason; partial unique `(tenant_id, day) WHERE trigger='nightly'`), `kb_regression_result` (per `(run, case)`: outcome pass/fail/error, passed, verdict, tier, `cited_document_ids BIGINT[]`, reason, diagnosis_group, latency_ms). CHECKs catalog-guarded, RLS ENABLE + tenant policy on all 3, lock-free `schema_complete`, self-skips without the KB layer. |
| `services/runtime/migrations/__init__.py` | registered after `kb_unanswered_diagnosis`; 2 comment lines folded (worker-owner backfill, persona-name repair) → 500 LOC. |
| `services/runtime/knowledge/kb_regression_identity.py` | NEW — `REPLAY_SCOPE = "kb-regression-replay"`, `REPLAY_ACTOR_PREFIX = "kb-replay:"`, `replay_actor()`, `is_replay_actor()`. |
| `services/runtime/knowledge/kb_regression_store.py` | NEW — the one reader/writer: `mark_case` (re-redacts with the turn redactor `TurnRedaction(capture_spec_policy())`, fail-closed → `RedactionFailed`), `get/list(cursor)/update/retire_case` (department-scoped via `read_scope` on the category snapshot), `cases_to_replay` (least-recently-replayed first, then oldest — a set bigger than the cap rotates), `create/start/finish_run`, `record_result` (idempotent per pair + counters), `list_runs`, `run_report` (groups, pass rate, delta vs previous completed/stopped run: `turned_green`, `turned_red`, per-group delta). |
| `services/runtime/knowledge/kb_regression_replay.py` | NEW — `evaluate()` (deterministic on the `done` frame), `ServiceChatClient` = golden `KbChatClient` with only `token()` overridden (runtime client-credentials token `agentos-runtime-<tenant>` + `scope=kb-regression-replay`), `service_session()` (one httpx client per run, token minted once up front → `ReplayIdentityUnavailable` fails the run), `execute_run()` (sequential, pacer `PAUSE_BETWEEN_TURNS_S=2s`, kill switch read before each turn + `paused` verdict stops, `TIME_BUDGET_S=2.5h`), `replay()` (step body; nightly run created once per day; `cap=0` = off; no active case = no run). Metrics: `agentos_external_calls_total{service="kb_chat",operation="regression_replay"}` + latency. |
| `services/runtime/activities/kb_lifecycle.py` | `regression_replay_body` + `_BODIES["regression_replay"]` + activity `kb_lifecycle_regression_replay` (in `KB_LIFECYCLE_ACTIVITIES`, so `worker.py` registers it unchanged). |
| `services/runtime/kb_lifecycle_daily_workflow.py` | `REGRESSION_REPLAY_ACTIVITY` appended LAST to `STEP_ACTIVITIES`; `STEP_TIMEOUTS` (replay: 3 h); optional payload `steps` filter + `regression_run_id` passthrough (the Portal "run now" runs ONE step for ONE tenant; the schedule's empty payload is unchanged). |
| `services/runtime/kb_settings_store.py` | NEW setting `kb.regression.max_cases_per_night` (int, group `answer`, default = max = 300, min 0 = paused; admin/DB-only like the other `_const` knobs) — shows on `/admin/kb-settings` automatically (UI copy label not added: ui-v2 is not mine; it renders the key). |
| `services/api/routes_kb_regression.py` | NEW — 8 routes, all `kb.admin`, tenant from token (table below). |
| `services/api/_v2_bootstrap.py` | include `routes_kb_regression.router` (next to the reconcile router). |
| `contracts/openapi/agentos-core.yaml` + `contracts/generated/*` | 5 paths / 8 operations + 13 `KbRegression*` schemas; `make contracts-gen` ok (ts typecheck, py import, rs fmt). |
| `services/tests/test_kb_regression_cases.py` | NEW — 30 tests. |
| `services/tests/test_kb_settings_admin.py` | `_EDITABLE` += the new key (registry pin). |

### Outside my file list (the service-identity path the brief asked for — minimal, each 1–4 lines)

| File | Change | Why |
|---|---|---|
| `services/api/auth.py` | `Principal.scopes` (from the verified `scope` claim) + `_refuse_reserved_username` also reserves `kb-replay:` | the door must see the optional scope; an IdP identity must never pose as the replay actor |
| `services/api/_kb_replay_principal.py` | NEW — `kb_chat_principal`: `kb.read` as before, OR a SERVICE principal with `kb-regression-replay` in `scopes` + a tenant → the same principal with username `kb-replay:<tenant>` and no roles/groups/departments | admits only that identity; widens nothing |
| `services/api/routes_kb_chat.py` | `POST /kb/chat` depends on `kb_chat_principal` instead of `require_permission("kb.read")` (1 line + import) | the replay asks the REAL door (quota, admission, kill switch, guard in/out, redaction, verifier, SSE) |
| `services/runtime/ai/kb_answer_frames.py` | `refuse`: `elif log_backlog and not is_replay_actor(turn.user_sub)` | a replay turn is the platform asking itself — never filed as unanswered (else +300 duplicate backlog rows a night) |

## API contract (for the UI stage)

| Route | Body / query | Response |
|---|---|---|
| `POST /kb/regression/cases` | `{unanswered_id, expected_kind, expected_document_id?}` | 200 `{case}`; 404 row not visible; 409 `REGRESSION_CASE_EXISTS {case_id}`; 422; 503 `REDACTION_FAILED` |
| `GET /kb/regression/cases` | `?status=active\|retired\|all&limit=&cursor=` | `{cases[], has_more, next_cursor}` |
| `GET/PATCH/DELETE /kb/regression/cases/{id}` | PATCH `{expected_kind, expected_document_id?}` | `{case}` (DELETE = retire, idempotent; PATCH on retired = 404) |
| `GET /kb/regression/runs` | `?limit=` (≤100) | `{runs[]}` each with `pass_rate` |
| `GET /kb/regression/runs/{id}` | — | `{run, results[], groups{code:{total,passed,pass_rate}}, pass_rate, previous_run_id, delta}`; `delta = {pass_rate, previous_pass_rate, turned_green[], turned_red[], compared_cases, groups{code:{pass_rate, previous_pass_rate}}}` or null |
| `POST /kb/regression/runs` | — | 200 `{run, workflow_id}` (run `queued`); 409 `REGRESSION_RUN_ACTIVE`; 503 `REGRESSION_QUEUE_UNAVAILABLE` (run recorded `failed/dispatch_failed`) |

`case` = `{id, question_redacted, expected_kind, expected_document_id, expected_document_title, source_unanswered_id, source_group, category_id, status, created_by, created_at, updated_at, retired_by, retired_at}`.
Result `reason` vocabulary: `answered`, `answered_without_expected_document`, `expected_answer_got_<verdict>`, `asked_back`, `expected_ask_back_got_<verdict>`, `refused`, `expected_refusal_got_<verdict>`, `infra_error`, `transport_<status>`. Run `stop_reason`: `kill_switch`, `time_budget`, `dispatch_failed`, or the exception class (`ReplayIdentityUnavailable`, …).

## Autonomous decisions

- **Real entry point = API `POST /kb/chat` via `AGENTOS_API_INTERNAL_URL`**, not the BFF: the BFF is the browser session token handler (OIDC cookie + CSRF) and only proxies to this handler with a bearer; a service has no browser session. Every gate of the turn runs. Same worker→API path as `runtime_session_client`.
- **Identity = existing per-tenant runtime client + an OPTIONAL client scope** (pattern of `mcp_external_identity.EXTERNAL_SCOPE`), so a default runtime token can never reach the chatbot. No new Keycloak client, no new realm role, no RBAC matrix change.
- **Group of a result = the case's snapshot of the backlog row's `diagnosis_group`** ("pass rate by RCA group" = progress on the group the case came from); the replay turn's own trace is not stored (replay turns write no backlog row by design).
- **Question replayed = the stored redacted text** (OQ-2): placeholders like `«NAME_1»` are asked as-is. Replay asks without the original employee's department/roles (the backlog keeps neither) — a department-dependent case replays as a department-less ask.
- **Mark re-redacts** the backlog text with the turn redactor (rows written before R-9b may hold PII — the held-out found 14/46 NER leaks); a redaction fault refuses the mark (503), nothing stored. The question is not editable (no new free text enters the set).
- **Cap** = platform-scope setting (the KB settings store is platform-scoped by design) applied per tenant; ceiling 300 = B's OQ-3 number; 0 pauses. Selection rotates by least-recently-replayed.
- **Run-now reuses `KbLifecycleDailyWorkflow`** with a `steps` filter (no new workflow to register in `worker.py`).

## Exit gate

- **New tests** `services/tests/test_kb_regression_cases.py`: 29 passed (with `test_kb_openapi_route_coverage`, `test_kb_settings_admin`, `test_kb_lifecycle_job`, `test_kb_chat*`, `test_kb_unanswered_diagnosis`: 195 passed, 2 failed = the known `/kb/chat/recheck` baseline). Auth/guard/RBAC/lifecycle sweep: 285 passed, 1 failed = the known `guard_surfaces[intent]`.
- **Red-on-revert** (each fix reverted in place → its test, then restored):

| Fix reverted | Test | Reverted | Restored |
|---|---|---|---|
| backlog skip for replay actor (`kb_answer_frames.refuse`) | `test_a_replay_turn_is_never_filed_as_unanswered` | RED | GREEN |
| scope check in `replay_principal` | `test_kb_chat_admits_only_the_scoped_service_identity` | RED | GREEN |
| re-redaction at mark | `test_mark_stores_the_redacted_question_and_snapshots_the_row` | RED | GREEN |
| nightly cap in `cases_to_replay` | `test_nightly_cap_is_honoured_and_rotates` | RED | GREEN |
| kill-switch read before each turn | `test_kill_switch_stops_the_run` | RED | GREEN |
| delta `turned_green` | `test_replay_scores_each_case_by_group_and_records_the_delta` | RED | GREEN |
| reserved `kb-replay:` username | `test_an_idp_identity_cannot_carry_the_replay_actor` | RED | GREEN |
| one-nightly-per-day index | `test_migration_is_idempotent_and_complete` | RED | GREEN |

- **Migrations twice** on a throwaway DB (`kbl3_replay_migtwice` on :5434, full `python -m services.runtime.migrate` ×2): exit 0 / exit 0; 3 tables with `relrowsecurity = true`, 3 policies; DB dropped.
- **ruff** clean on every touched file. **Budgets:** routes 246/400, store 391, replay ~270, migration 186, identity 48, principal 47, `kb_lifecycle` 390, workflow 104, `auth.py` 474, `routes_kb_chat` 367/400, `kb_answer_frames` 462, `kb_settings_store` 313, `migrations/__init__` 500/500, test 530/800.
- **Suite** `pytest services/tests/test_kb_*.py -n 4`: 6253 passed, 4 failed, 5 skipped — `openapi_route_coverage` ×2 (only `/kb/chat/recheck`), `TestOneClock`, and `test_kb_operations_are_bare_paths_and_default_deny` (mine: KB POSTs must answer 200 — fixed by returning 200 instead of 201/202, contracts regenerated, test green on rerun).

## Not done / for later stages (ledger these — TECHDEBT.md is not mine this stage)

1. **Provision the optional client scope** `kb-regression-replay` on every `agentos-runtime-<tenant>` client (kind: `infra/keycloak` provisioner like `provision-mcp-external-scope.py`; CI realm: DevOps/realm admin). Until then the replay run fails loud with `stop_reason=ReplayIdentityUnavailable` (no 300 error rows). Needed for the stage-4 kind/CI E2E. P1.
2. **UI** (stage 3 UI agent): "Đánh dấu ca kiểm" on the Unanswered tab, cases list, runs + report (by group, delta), "Chạy ngay"; Portal label/hint for `kb.regression.max_cases_per_night` in `KbSettingsPanel.tsx` `COPY`. User guides VN/EN.
3. **Seed the 114 RCA questions** as long_chau cases on CI after deploy (T-3 text) — through `POST /kb/regression/cases` per backlog row id (data stays in the tenant DB, never the repo).
4. Replay turns still create `kb_conversation`/`kb_message` rows owned by `kb-replay:<tenant>` (≤ 300/night/tenant) and count in per-tenant turn metrics/dashboards → retention + a dashboard filter on that actor. P2.
5. Fidelity: no department/roles of the original asker on the replay (by OQ-2 design); a department-scoped case may need `ask_back` as its expectation. P3 note.
6. A run-now for a tenant that `kb_warnings.tenants()` does not list stays `queued` (the daily job plans only tenants with lifecycle documents). P3.
