# teach-recorded-workflow-e2e — Stage 1 · S1-E (T-5: R-14 deterministic part, R-15, R-18)

Owner: KhoiPD@fpt.com · 2026-10-21 · branch `feat/v3-teach-recorded-workflow` (uncommitted, nothing staged)

## Files changed

| File | Change |
|---|---|
| `services/runtime/activities/notify_send.py` | **new** — `notify_send` activity (the `notify` executor) |
| `services/runtime/run_summary.py` | **new** — deterministic numbers, `finalize`, `attach_narrative` (T-8 hook), `summary_text`, `run_result_card`, `publish`, `agentos_run_summary_total{narrative_status}` |
| `services/api/routes_notify_recipients.py` | GET/PUT `/workflows/{wf_id}/notify-recipients` (stub filled) |
| `services/api/routes_run_summary.py` | GET `/runs/{run_id}/summary` (stub filled) |
| `services/notifications/service.py` | `send_text()` (no templating, never raises, closed `outcome`), `channel_enabled()`, `count_send()`, `agentos_notify_send_total{channel,outcome}` on every path of `notify()`; `NotificationResult` + `outcome`, `message_id` (defaults → backward compatible) |
| `services/integrations/fptchat/client.py` | `agentos_fptchat_request_seconds{endpoint}`, `agentos_fptchat_errors_total{code}` (`circuit_open · rate_limited · http_<n> · timeout · transport`); circuit breaker + rate limit unchanged |
| `services/runtime/migrations/notify_recipients.py` | + table `notify_sends` (idempotency ledger, PK `(run_id, step_id)`, named inline CHECK `chk_notify_sends_status`, RLS policy) — same module ⇒ already registered by S0-B |
| `services/runtime/specs/step_vocab.py` | `notify` removed from `_SPEC_BACKED_KINDS` (docs); routes to `activity` via the registry |
| `services/runtime/worker.py` | `_with_run_summary(set_run_status)` — run-completion hook (see Decisions) |
| **outside my list (unowned in Stage 1, registry one-liners — please confirm)** `services/runtime/ai/activity_graph.py` | `ACTIVITY_BY_SKILL_TYPE["notify"]="notify_send"`, `OUTPUTS_BY_SKILL_TYPE["notify"]=("notify_receipt",)` — THE canonical registry for activity-backed kinds; without it `compile_activity_step` raises, so TD-0662 cannot close in `step_vocab` alone |
| **outside my list** `services/runtime/activities/__init__.py` | `from . import notify_send` (registers it in every process — the API's trial runner calls `activities.get()` too, so a worker-only import would KeyError the teach trial) |
| tests (new) | `test_teach_rec_notify.py` (12), `test_teach_rec_notify_routes.py` (7), `test_teach_rec_summary.py` (15) |
| tests (existing, behaviour I changed) | `test_step_vocab.py` (notify is now `activity` with/without spec — split into its own test), `test_device_action_step.py::test_the_onboarding_lane_double_compiles_to_the_golden_s_steps` (golden `notify_0` activity `None` → `notify_send`) |

## Contracts / shapes

- Compile: a `notify` node (spec or not) ⇒ `{"type":"activity","activity":"notify_send","inputs":{},"config":<node data.config>}`; output `notify_receipt {status: sent|skipped|dry_run|already_sent|ambiguous, channel, recipients_count?, message_id?}`. `config.channel` ≠ `fptchat` ⇒ `ValueError NOTIFY_CHANNEL_UNSUPPORTED`.
- notify_send order: trial (`initiator=='trial'`) ⇒ `dry_run`, never sends · claim `notify_sends` (sent/sending ⇒ no re-send, metric `outcome=duplicate`, audit `notify.send.duplicate`) · channel off for tenant ⇒ `skipped` (audit `notify.send.skipped`) · recipients = owner (`owner` row whose `added_by` = run owner; run owner = `runs.initiator`, or `workflows.owner_sub` for `scheduler`/`system`) else Keycloak admin lookup by username, + active `extra` rows · extras sent ONLY if a guarded `approval` is a `depends_on` ancestor in the pinned definition, else dropped + audit `notify.send.extras_blocked` · nobody ⇒ `ValueError NOTIFY_NO_RECIPIENT` · text = `run_summary.summary_text` (code copy + numbers + verified narrative only + Portal link; never a file) · result ⇒ `notify_sends.status` + audit `notify.send.{sent|failed|skipped}` (count only, no addresses); `failed` ⇒ `RuntimeError NOTIFY_SEND_FAILED` (retryable, row `failed` so the retry sends).
- Portal link = `config_tunables.integration_url("portal", "", tenant)` + `/runs/{id}` ⇒ tenant data key **`integration.portal_url`** (new data key, admin-settable through tenant_config); unset ⇒ Portal-relative `/runs/{id}`.
- `GET /workflows/{wf}/notify-recipients` → `NotifyRecipientList` (active rows only; validated against the OpenAPI schema in a test). Owner reading it stores their claim email as the `owner` row per notify step (idempotent). 404: unknown / other tenant / not owner-or-admin. PUT: full extra list; diff ⇒ insert/soft-remove + audit `notify.recipient.added|removed` (payload workflow_id, step_id, email; actor); a change touching anyone but the caller needs `workflow.edit` (403); unknown step / bad email / >50 ⇒ 422; owner address & duplicates ignored. Notify steps = compiled steps with `activity=="notify_send"` or graph nodes of kind `notify`.
- `GET /runs/{id}/summary` → `RunSummary` (schema-validated in a test). 404 unknown / not visible (`_run_visible_to`) / no summary; a finished run with no row is summarised on read (same idempotent `finalize`).
- Summary numbers: `counts` from the LAST succeeded step whose output holds a frame with `_match` (records / frame-envelope / TableRef — ref read column-projected): `match→matched, mismatch→mismatched, missing_right→only_left, missing_left→only_right`, other values → `unclassified`; no reconcile ⇒ last report's `result_rows`. `rules[]`: per step carrying `source_br` (step/spec/op provenance, same carriers as `rule_coverage.py`) whose own and every upstream step have exactly one top-level frame: `rows_before`=Σ upstream rows, `rows_after`=own rows, label = step title (rules of one step share its counts).
- Run event: `store.audit(event_type="run_result", payload={"narrative_status"})` ⇒ SSE frame on `topic_run_events(run_id)` = `{"narrative_status", "run_id"}` = contract `RunResultEvent` (tested).
- Chat card: `run_result` card per S1-B's `chat_card_schema` (`{card, run_id, numbers, narrative, narrative_status, artifacts[{name, object_key}]}`, validated). Pushed into the teach session the workflow was activated from (`workflows.activated_by_session`) via `TeamsChatStore.append_message(..., role="assistant", phase="run_result", turn_id="run_result:<run>:<status>", tool_calls=[{"card": <card>}])`.
- `attach_narrative(run_id, text, status, store=None)` for T-8: `verified` needs text and stores it; `held`/`none` store NULL; re-publishes event + card; metric.

## Tests (PG 5434, `-n 0`, worker `teach_s1e`)

- New: `test_teach_rec_notify.py` + `_notify_routes.py` + `_summary.py` → **34 passed**; with `test_device_action_step.py` + `test_step_vocab.py` → **75 passed**.
- Red-when-removed verified by mutation: notify registry entry (compile), `_claim` (rerun), trial branch, `extras_approved`, narrative keep rule → each 1 failed.
- Existing touched-area suites: step_vocab, fptchat_client, notifications_service, fptchat_wiring, routes_notification, me_notifications, worker_metrics_endpoint, worker_memory_activation, worker_graceful_shutdown, worker_result_failure, activity_run_steps_per_node, temporal_namespace_parity, teach_recorded_migrations, orchestration_designer, trial_activity_sandbox, dataset_activity_graph, mrm_per_node_run_steps, session_death_reason, cross_domain_compile, barrier_registry → **174 passed, 5 skipped** (+ step_vocab fixed); notify-related: builder_copilot, coherence_p6a/p2b, contract_dead_end, cross_domain_dsl, device_action_step, mcp_teach_proposal, routes_mcp_and_proposals, sample_data_generator, skill_types_registry, skill_type_backfill, spec_generator, spec_workflow, activate_flow, guard_surfaces → **283 passed, 1 failed (not mine, below)**.
- `test_spec_workflow.py::TestCrossStepWiring::test_divergent_input_wired_to_sole_dependency_output` is red (`_fetch_receipt` injected) — still red with my `activity_graph.py` change reverted ⇒ caused by S1-C's in-flight `spec_workflow.py` edit (or pre-existing); not mine.
- `ruff check` on all files: clean. `lint-guardrails.sh --staged` (temp index, my files only): PASSED WITH WARNINGS — 8 `except Exception` warnings, all pre-existing lines of fptchat/notifications except `send_text`'s (documented "never raises" contract). Sizes: all within budget (largest `worker.py` 442, `run_summary.py` 382).

## Decisions (autonomous, for spec §D-19)

- AD-S1E-1 **Run-completion hook without editing `workflow.py`**: `worker.py` registers a wrapper under the SAME activity name `set_run_status`; for `succeeded|degraded` it schedules `run_summary.finalize` on a worker thread after the status write returns (no workflow-history change ⇒ replay-safe; a slow MinIO read can never delay/fail the terminal write). Backstop: `GET /runs/{id}/summary` finalizes a finished run with no row. The in-process dev Executor has no hook (GET backstop covers it). Failed/cancelled runs get no summary (run_status card already covers them).
- AD-S1E-2 **Idempotency store** = new `notify_sends` table (no existing notification log table exists; `run_summaries` is one row per run and the notify step runs BEFORE run completion, so it cannot hold the send). At-most-once on an in-flight crash (`sending` is never re-sent).
- AD-S1E-3 **Notify runs before the run ends**, so its message uses the stored summary if any, else numbers computed from the steps finished so far (same `compute_numbers`). No narrative at that point (T-8 may reorder).
- AD-S1E-4 **Extras governance enforced at send time** (fail-closed for the write, owner still told) because recipients change after activation; the activation-gate wiring is a request (below).
- AD-S1E-5 Owner recipient = run initiator (person) else workflow owner; email from the stored claim row else Keycloak admin lookup (same pattern as `dataset_read_access`).
- AD-S1E-6 Channel off ⇒ `skipped`, checked before recipients (keeps the local `mcp_onboarding` lane green when FPT Chat is disabled).
- AD-S1E-7 Only `fptchat` is implemented; `email`/`webhook` fail loud (`NOTIFY_CHANNEL_UNSUPPORTED`).

## REQUESTS TO OTHER OWNERS

1. **Orchestrator / MCP-gate owner (`services/runtime/tools/mcp_gate.py`)** — R-5 activation gate: a notify step with any active `extra` recipient is an L3 external write. Add to `activation_block_reason(definition, tenant_id, store)` (it has the store + tenant): for each step with `activity=="notify_send"`, if `SELECT 1 FROM notify_recipients WHERE tenant_id=%s AND workflow_id=<definition id> AND step_id=<step> AND role='extra' AND status='active'` exists, include it in `levels` at `"L3"` (then the existing `assert_approval_ancestor` + guarded-approval check applies). `notify_send.extras_approved(definition, step_id)` is the same proof at send time.
2. **S1-F (`teams_chat_store._chat_turn_event`)** — carry the card: when an assistant row's `tool_calls` contains `{"card": …}`, put it into the `chat_turn` payload `card` (contract `TeachChatTurnPayload.card`), so the other door sees the `run_result` card live, not only on reload.
3. **S1-C (`workflow.py`)** — nothing required (hook is worker-side). If you prefer an explicit history step instead, tell the orchestrator; do not add both (finalize is idempotent but the card would be computed twice).
4. **Orchestrator (config home)** — optional env default for the Portal base (`AGENTOS_PORTAL_BASE_URL` in `config_integrations.py`, passed as the `default` of `integration_url("portal", …)`); today only the tenant data key exists.
5. **T-11 lane** — the notify step now really calls FPT Chat when `AGENTOS_FPTCHAT_ENABLED=true`: point `AGENTOS_FPTCHAT_BASE_URL` at the stub; the stub sees `POST /bot/<token>/send-message {"userEmails":[…], "text":…}`. `mcp_onboarding` golden expects `notify_0: succeeded` — true when the channel is off (skipped) or the stub answers 2xx.
6. No activity registration requests from S1-C/S1-D found in their handoffs at the time of writing (S1-D handoff still in progress; S1-C none).

## Debt (for the ledger)

- P3: `chk_notify_sends_status` declared inline — fold into `_status_vocab.VOCAB` when it is next touched.
- P3: `GET /notify-recipients` writes the owner claim row (idempotent side effect on a read) — move to activation when T-9 lands the activate panel call.
- P3: `config_tunables._tenant_config_value` imports `services.api.app` — heavy on the worker path of `portal_run_link` (pre-existing pattern).
- P2: per-rule impact is per step, not per op (an op-level row count is not recorded by the interpreter) — rules on one step share counts.

## Versions

httpx 0.28.1 (Context7 `/encode/httpx`: `MockTransport(handler)` as transport is the documented test pattern), prometheus_client 0.26.0, temporalio 1.30.0 (unchanged; `activity.defn(name=…)` wrapper). No new dependency.
