# Review patch — teach_pc (notify · run summary · events · run-stream ids)

Agent `teach_pc`, 2026-10-22. Input: `rev_notify_events.md` (NE-1…NE-12) and `rev_ui.md` UI-1 (server side).
No commit, no kind. Tests: PG 5434, `-n 0`, worker `teach_pc`.

## Finding → fix → test → status

| ID | Sev | Root cause (layer) | Fix | Test (red when reverted) | Status |
|---|---|---|---|---|---|
| UI-1 | P1 | Orchestration/Observability: `sse_bus` numbered run frames with a per-pod in-memory counter, so ids meant nothing on another replica or after a restart | Durable per-run log `run_stream_events` (+ counter `run_stream_seq`, migration `migrations/run_stream_events.py`, registered in `_steps_platform._apply_teach_recorded_workflow_postgres`). `sse_bus.publish/publish_sync` append every `runs:<run_id>` envelope first (`services/runtime/run_stream_events.persist_for_topic`) and return the run's `seq`. `GET /runs/{id}/events` now replays from Postgres and tails on the bus wake-up (`sse_drain.drain_durable`, the shared loop that `GET /teach/{id}/events` now uses too). The SSE `id` is the seq; `Last-Event-ID: N` replays `seq > N`; no header, `0`, or an unreadable header replays the whole retained log (same rule as the teach stream, so it also covers UI-2 server side). A failed append raises and is counted `agentos_run_stream_persist_errors_total` (fail loud). Wire shape unchanged: `data` = the same ADR-0005 envelope, `event` = kind. | `test_teach_rec_pc_streams.py::test_run_stream_ids_are_durable_across_pods_and_restarts`, `test_no_last_event_id_replays_the_whole_log`, `test_a_live_frame_is_read_from_the_log_after_the_wake_up`, `test_a_frame_that_cannot_be_made_durable_is_refused_and_counted`, `test_other_topics_stay_in_memory` | ✅ |
| NE-1 | P1 | Tool/Governance: the `(run, step)` ledger row was claimed `sending` before any work that could raise | `notify_send` restructured: read-only ledger check → `_prepare` (recipients, policy, approval proof, summary text) → claim → send → settle. Every DB/IO phase goes through `_with_retry` (3 attempts, exponential backoff `0.5·2^n` + `store_boot.jittered_delay`), then `RuntimeError NOTIFY_RETRY_EXHAUSTED` (fail loud; the Temporal policy then retries). Permanent errors (`ValueError`, `PermissionError`) raise at once. Idempotency kept: the claim re-checks `sent`/`sending` atomically. | `test_teach_rec_pc_notify.py::test_a_transient_fault_while_composing_is_retried_and_the_message_is_sent`, `test_a_persistent_fault_fails_loud_without_claiming_and_the_next_attempt_sends` | ✅ |
| NE-2 | P1 | Governance: two "run owner" rules (sender vs access gate) | New `services/runtime/run_owner.py::run_owner` (initiator for a person's run, else workflow `owner_sub`/`created_by`; `NON_PERSON_INITIATORS = {"", scheduler, system, trial}`). `notify_send` uses it. `routes_runs_views._run_owner_access` (the canonical gate behind run detail, summary, artifacts, stream) also admits the workflow owner of an unattended run. It reads the workflow row only for such a run. Not added: blanket `workflow.view` access, which would reopen the co-tenant run leak this gate closed. | `test_the_workflow_owner_opens_the_summary_of_a_scheduled_run` (owner 200, co-tenant 404), `test_one_run_owner_rule_for_sender_and_gate`, `test_a_persons_run_never_reads_the_workflow` | ✅ |
| NE-3 | P1 | Orchestration: `purge_expired` had no caller | Wired into the existing API periodic task `services/api/devices_gc.reap_once` (sweeps `teach_events_purged`, `run_stream_purged`; metrics `agentos_devices_gc_rows_total{sweep}`, errors counted). No new scheduler. `teach_events` docstring updated. | `test_teach_rec_pc_streams.py::test_the_reaper_purges_both_stream_logs_past_thirty_days`; `test_devices_gc.py` updated (see below) | ✅ |
| NE-4 | P2 | Tool: a timeout became `failed`, so the retry could send twice | `fptchat`: `FPTChatError.ambiguous`; `_NOT_SENT_ERRORS` = ConnectTimeout, PoolTimeout, ConnectError, ProxyError, UnsupportedProtocol, LocalProtocolError are definite. Every other timeout or transport fault is ambiguous. `send_text` returns outcome `ambiguous`, counted. `notify_send` keeps the row `sending`, audits `notify.send.ambiguous`, returns receipt `ambiguous` and is never re-sent. An HTTP error answer, open circuit or rate limit is still `failed` and retried. | `test_a_read_timeout_is_ambiguous_and_never_re_sent`, `test_a_connect_failure_is_a_definite_refusal_and_the_retry_sends` | ✅ |
| NE-5 | P2 | Drift: the mid-DAG notify cannot see the end-of-run narrative | **Autonomous decision AD-PC-1**: the FPT Chat message carries deterministic numbers + link only. The verified narrative stays on the run page and chat card. Documented in `notify_send` rule 8. The orchestrator should add it to spec §Design D-12. | n/a (documentation) | ✅ (AD) |
| NE-6 | P2 | Security/Validation: `redact_obj` masked card ids (`object_key`); contract text promised secret scrubbing that does not exist | `teach_events._redact_value` masks free text but leaves identifier/enum keys of nested objects alone (`card`, `*_id`, `*_key`, `*status`). The OpenAPI `stream_teach_session_events` description now states what is actually masked. The stored payload stays redacted per spec D-14. The live vs reload difference in chat text is the UI's part (see REQUESTS). | `test_a_stored_card_keeps_its_ids_and_masks_its_free_text` | ✅ server side |
| NE-7 | P2 | Governance: extras not gated at activation | **Not patched here.** `services/api/_teach_activation_extras.py` is being edited by another agent (MAP-10). The PUT door cannot refuse extras, because adding extras that require an approval is the documented contract (`requires_activation_approval`). See REQUESTS. | — | ➡ REQUEST |
| NE-8 | P3 | Doc: GET has a side effect | OpenAPI GET description documents the idempotent owner-row write and the real access rule (owner/admin, others 404). Generated TS regenerated. | contracts-gen | ✅ |
| NE-9 | P3 | Keycloak HTTP call inside the claim transaction | `resolve_recipients` reads rows only; the Keycloak fallback runs in `_prepare` after the connection is closed. | `test_the_directory_lookup_runs_with_no_transaction_open` | ✅ |
| NE-10 | P3 | Audit row without `tenant_id` | `routes_admin_notify_policy` passes `tenant_id=norm`. | `test_the_domain_policy_audit_is_tenant_scoped` | ✅ |
| NE-11 | P3 | `definition` vs `definition_json` | Not patched (same file as NE-7). See REQUESTS. | — | ➡ REQUEST |
| NE-12 | P3 | LLM narrative inside an API request thread | `run_summary.finalize(..., narrate=False)` is used by the GET backstop: numbers only. | `test_the_read_backstop_never_calls_the_narrative_model` | ✅ |

Mutation check: each test above was run with its fix reverted and failed. The mutations covered card redaction, the bus persist, both purge sweeps, the owner gate, the backstop narrate, the timeout classification and the audit tenant.

## Files changed
- New: `services/runtime/run_stream_events.py`, `services/runtime/migrations/run_stream_events.py`, `services/runtime/run_owner.py`, `services/tests/test_teach_rec_pc_notify.py`, `services/tests/test_teach_rec_pc_streams.py`.
- Edited: `services/api/sse_bus.py`, `services/api/sse_drain.py` (`drain_durable`, `resume_point`), `services/api/routes_streams.py`, `services/api/routes_teach_events.py` (now on the shared drain; poll constants re-exported), `services/runtime/activities/notify_send.py`, `services/notifications/service.py`, `services/integrations/fptchat/{client,exceptions}.py`, `services/runtime/run_summary.py`, `services/api/routes_run_summary.py`, `services/runtime/teach_events.py`, `services/api/routes_runs_views.py` (NE-2 gate), `services/api/devices_gc.py` (NE-3), `services/api/routes_admin_notify_policy.py` (NE-10), `services/runtime/migrations/_steps_platform.py` (registration), `contracts/openapi/agentos-core.yaml` + `contracts/generated/ts/openapi.ts` (descriptions only).
- Existing test edited because the behaviour of its module changed: `services/tests/test_devices_gc.py`. The `calls` fixture now stubs the two purges and expects 8 sweeps.

## Contracts / shapes
- `/runs/{run_id}/events`: frame `id` = durable per-run `seq`, which is monotonic and gapless and the same on every replica. The `data` envelope `{event,data,ts,run_id?,trace_id?,tenant?}` and the `event` name are unchanged. With no `Last-Event-ID`, `0` or an unreadable header, the whole retained log is replayed. This is a behaviour change: before, no header meant tail only. Clients fold state, so a replay is harmless. The Portal (`RUN_STREAM_FROM_START="0"`) and Cowork already send `0`.
- `sse_bus.publish_sync(topic_run_events(..))` returns the durable seq and raises if the append fails. Every existing caller already wraps it as best-effort and logs.
- `notify_receipt.status` gains `ambiguous` after a timeout. It existed before only for a duplicate. Ledger statuses are unchanged: `sending` = delivery unknown.
- `send_text` outcome gains `ambiguous`. Metric label `agentos_notify_send_total{outcome="ambiguous"}`.
- New metric: `agentos_run_stream_persist_errors_total`. New gc sweep labels: `teach_events_purged`, `run_stream_purged`.

## Gates (real numbers)
- Area suite (`test_teach_rec*.py`, `test_sse*`, `*migration*`, `test_notif*`, `test_fptchat*`, `test_devices_gc`, `test_run_user_isolation`, `test_artifact_tenant_isolation`, `test_teams_sse_stream`, `test_gating_sse*`; 78 files): **888 passed, 1 skipped**. This includes other agents' in-progress pb/pe test files.
- New tests: 10 + 7 passed.
- ruff: clean on every changed file. Budgets: all within limits. The largest are `run_summary.py` 393/500 and `notify_send.py` 347/500.
- `make contracts-gen`: ok (ts/py/rs). `make contracts-check` exits 2 only because the regenerated `contracts/generated/ts/openapi.ts` is not staged. The check diffs the worktree against the index, and I did not stage because the index is shared. Regeneration is deterministic. Stage it with the yaml at commit time.
- Broad run/audit suite (`test_run*`, `test_approval*`, `test_de_*`, `test_edge*`, `test_map*`, `test_worker_activ*`, `test_audit*`): see the last line of this file.

## Decisions
- AD-PC-1 (NE-5): FPT Chat carries numbers only.
- AD-PC-2 (UI-1): no header replays the whole retained log, consistent with the teach stream. This removes the subscribe/head race and gives UI-2 server-side hydration.
- AD-PC-3 (NE-2): no blanket `workflow.view` access to runs. The owner of an unattended run is the workflow owner.
- AD-PC-4 (UI-1): no FK from `run_stream_events` to `runs`, because publishers may name a run before its row commits. Retention is 30 days, the same as teach events. Counter rows are kept so a seq is never reused.

## Debt (for the ledger)
- P3: `GET /runs` (list) still filters by `initiator`, so a scheduled run does not appear in its workflow owner's run list, although it opens by link. Fix in `store.list_runs` with an OR on the workflow owner when the initiator is not a person. Not done here: `store.py` belongs to another area.
- P3: on a wake-up that carries no seq, `drain_durable` chases `last_seq+1` for up to 3 s, even when the row was already read by the safety poll. That costs a few extra small reads. Fix: carry the seq in the run wake-up envelope.
- P3: a commit acknowledgement lost on the claim (commit ok, connection drops) leaves `sending`, so the next attempt reports ambiguous. This is at-most-once by design and is audited.

## REQUESTS TO OTHER OWNERS
1. Owner of `services/api/_teach_activation_extras.py` (MAP agent), NE-7 + NE-11. In `persist_activation_extras`:
   - Write the param sets and the recipients in ONE transaction.
   - After the extras are written on that cursor, call `services.runtime.workflow_versions.publish._assert_mcp_gate(cur, row["definition"], tenant_id, workflow_id)`. On `PublishRefused('approval_required')`, raise `ActivationExtrasInvalid(NOTIFY_EXTRAS_KEY, [{type: "approval_required", ...}])` so nothing is written and activation fails where D-12 puts the gate.
   - Use `row.get("definition")` for both uses on the row (NE-11).
2. UI owners (Portal `teachLiveReducer`, Cowork `useTeachLive`), NE-6 / UI-4. A live `chat_turn` payload is identity-masked (spec D-14), while the transcript GET is raw. Treat a `chat_turn` from the other door as a signal to refetch the transcript (or keep the masked text until reload), not as display text. Server side, `Last-Event-ID: 0` on `/runs/{id}/events` now replays the durable log on any pod. `startRunEpoch` stays safe and is now redundant but harmless.
3. Orchestrator: add AD-PC-1…4 to spec §Design, and the debt rows above.

## Versions
httpx exception hierarchy checked via Context7 (`/encode/httpx`). No new dependency.

Broad run/audit suite (30 files: `test_run*`, `test_approval*`, `test_de_*`, `test_edge*`, `test_map*`, `test_worker_activ*`, `test_audit*`): **371 passed**.
Note: one accidental whole-suite invocation (empty file list) was killed after ~30 min with no result; no deployment or kind use.
