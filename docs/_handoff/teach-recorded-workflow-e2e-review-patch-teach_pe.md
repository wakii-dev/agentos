# teach-recorded-workflow-e2e — review patch: devices / edge (agent teach_pe)

> Findings: `docs/_handoff/teach-recorded-workflow-e2e-review.md` Pass 1, area file `rev_devices.md` (DEV-1…DEV-16).
> No kind use, no commit. Every fix has a test in `services/tests/test_teach_rec_pe_review.py` (16 tests), each
> verified **red when the fix is reverted** by a mutation script (13/13 mutations → red; results below).

## Finding → fix → test → status

| ID | Sev | Root cause (layer) | Fix | Test (red when reverted) | Status |
|---|---|---|---|---|---|
| DEV-1 | P2 | `jobs_transitions.requeue` had no kind check: a settled run-less job could be re-queued, which un-pinned it, and a later outcome was ignored by `ingest`. The "waiting" list also showed run-less jobs, because `live_run_sql` treats `run_id NULL` as a live run. | `requeue` refuses `RUNLESS_KINDS` with 409 `conflict` (the retry path is a new test replay or probe). `GET /devices/jobs/waiting` now filters `run_id IS NOT NULL`. `runless_results` docstring states the invariant. | `test_a_settled_runless_job_is_not_requeued_nor_listed_as_waiting` | ✅ |
| DEV-2 | P2 | Expiry (`_degrade_overdue`) moved only the job. The evidence row was settled only by the report path or by a read. | `_degrade_overdue` now returns `job_id, kind` and settles each run-less job through `runless_results.settle` in the **same transaction** (`_settle_runless`). The test replay becomes `error/timeout`. The probe treats `degrade_reason=timeout` as `offline` (the machine never answered), and `ingest` returns offline ids for a notice. The notice comes from a new **notice outbox**: `login_notice.owed_probe_notices` (bounded to 24 h), drained by `probe_upcoming_firings` in each devices-GC pass. It also catches a notice lost between commit and send. `replay_test.get` re-reads the row after `job_lifecycle` because expiry can settle it there. | `test_an_expired_probe_settles_offline_and_the_sweep_tells_once`, `test_an_expired_test_replay_settles_in_the_sweep_not_only_on_read` | ✅ |
| DEV-3 | P2 | `_param_set_row` looked up a row by `row_key` within the tenant only. | The lookup now joins `workflows` and requires `COALESCE(NULLIF(w.owner_sub,''), w.created_by) = caller` (`owner_of` semantics). Someone else's row gets the same 422 `param_invalid` as an unknown row, so the answer is not an existence oracle. | `test_a_param_set_row_of_someone_elses_workflow_answers_like_an_unknown_one` | ✅ |
| DEV-4 | P2 | Test replay and attach loaded the recording by `(id, tenant)` only. | New `services/api/_device_recording_access.require_recording` (split out for the 400-LOC route budget) applies the owner rule to a provisional recording. When the session exists, the owner is the session owner (the `require_session` rule). When the session is gone, the owner is `recorded_by`, so an orphaned draft never becomes visible to everyone. It answers 404. Used by `POST /devices/test-replays` **and** `POST /devices/recordings/{id}/attach`, which had the same gap. `step_recordings.recording_in_tenant` now also returns `skill_id`, `team_session_id` and `recorded_by`. | `test_a_coworkers_provisional_recording_is_not_reachable_by_id` | ✅ |
| DEV-5 | P2 | The park notice and the probe notice were de-duplicated separately (by run/step vs by probe row). | `on_awaiting_login`: after parking, `login_notice.probe_notice_for_firing` looks for a `login_required` probe of this workflow, origin and profile_key whose firing falls in [now − login wait, now + lead] and that already has `notified_at`. If one is found, no FPT Chat is sent, and `supersede_probe_task` completes that probe's pending inbox task through `human_inbox.complete_task` (`{"superseded_by_run": run_id}`). The person ends up with one message and one open task, the run's. | `test_a_run_parked_after_a_notified_probe_sends_no_second_notice` | ✅ |
| DEV-6 | P2 | `probe_upcoming_firings` caught only `ProbeError`, and that was inside `_probe_firing`. | Each schedule is its own unit (`_sweep_row`) inside `try/except Exception`, with a log and `record_error("scheduled_device_probe", type)`, and the sweep continues. Notices are isolated per probe. `tenant_ids` is threaded through `_schedule_rows` and `owed_probe_notices`. `ORDER BY s.id` is deterministic. | `test_one_unreadable_schedule_does_not_stop_the_sweep` (bad tz row first; `tenant_ids` filter) | ✅ (see REQUEST R-1) |
| DEV-7 | P2 | `async report_job` ran the DB report, the S3 report read and the pandas parse inline. | The transaction moved into a sync `_apply_report` (report + audit + `runless_results.settle`), called through `asyncio.to_thread`. Follow-ups still run after commit. **"S3 reads unmetered" is not upheld:** `replay_test_ingest._read_object` and `device_download._head` / `load_device_table` go through `services.infra.s3_client.get_s3_client()`, whose `_MeteredS3Client` meters `get_object` / `head_object` (`EXTERNAL_CALLS`, `EXTERNAL_LATENCY`), so §6.7 already holds. | `test_the_report_and_its_settle_run_off_the_event_loop` | ✅ |
| DEV-8 | P2 | `prepare_step_list` saved `{**client_step, seq}`. | Each kept step is rebuilt from the **stored** step (`_kept_step`). The client contributes only `EDITABLE_STEP_FIELDS = {effect, submits}`. A recorded field sent with a different value is refused as `recording_invalid` (reason `format`, field names in the message). A field the client omits keeps its recorded value. The UI (`toStepListPayload`) already sends the stored steps unchanged plus effect/submits, so there is no FE change. | `test_a_save_cannot_rewrite_what_was_recorded`, `test_a_save_keeps_recorded_fields_and_takes_only_the_editable_ones` | ✅ |
| DEV-9 | P2 PLAUSIBLE | The probe is pinned to the freshest capable machine, while the firing's `replay_web` is unpinned (`user_scope`). | **Not changed. Recorded as an Autonomous Decision** (the review's minimum). Rationale: (a) probing every machine needs the unique index `(tenant, workflow, firing, origin, profile_key)` widened with `device_id`. That multiplies notices per firing, against the D-11 "≤ 1 notice per (lượt, origin, hồ sơ)" rule. (b) Pinning the firing to the probed machine trades availability (the run would wait for machine A even when B is signed in) for a check that is advisory by design (the device branch "never refuses a firing"; the run's own `awaiting_login` park is the real gate). The freshest machine is the one most likely to lease. Proposed AD text: *AD-PE-1: a pre-firing probe checks the owner's freshest capable machine; a run that leases on another machine and meets a sign-in page parks `awaiting_login` (D-11) — the probe is an early warning, not a placement decision.* | — | AD (orchestrator: add to spec §Design; ledger P3 if B wants multi-machine probing) |
| DEV-10 | P3 | `account_checks` emitted `expected: ""`. | An empty or whitespace-only value raises `ReplayPayloadError("param_missing", key=<check param>, detail="required")` at send time, and the value is trimmed. This edit is only inside `account_checks`; the relative-date call site (owned by PB) is untouched. | `test_an_account_check_without_a_value_fails_at_send_time` | ✅ |
| DEV-11 | P3 | `claim_probe_notice` claimed only when `notified_at IS NULL`. | A shared predicate `_NOTICE_OWED_SQL` allows at most one notice per reason: never told, **or** result `login_required` with `finished_at > notified_at` (the result moved after an offline notice). No migration is needed. | `test_an_offline_notice_does_not_swallow_the_login_notice` | ✅ |
| DEV-12 | P3 | GET and screenshot called `replay_test.get` (settle-on-read writes) before `_require_session`. | New `replay_test.session_of` does a plain read. The route helper `_require_replay_owner` runs before `get` on both routes. | `test_a_non_owner_read_never_runs_the_settle` | ✅ |
| DEV-13 | P3 | There were two runner SQLs, and the firing check used `LIMIT 1 ORDER BY s.id`. | One `session_probe.RUNNER_SQL` (`COALESCE(NULLIF(s.created_by,''), NULLIF(w.owner_sub,''), w.created_by)`) is now used by `workflow_runner` (manual check: enabled, active schedule first) and by `_schedule_rows` (sweep). `assert_device_sessions_checked` reads every active schedule of the workflow and picks the one whose just-due firing is the latest (`_fired_schedule`). This needs no change to `workflow.py`. | `test_the_runner_falls_back_like_the_sweep`, `test_the_firing_check_uses_the_schedule_that_fired` | ✅ (see REQUEST R-2) |
| DEV-14 | P3 | The `open_login` + `run_id` linkage has no producer. | **Not changed.** Narrowing it touches `contracts/schemas/edge-job.schema.json` (not my file, contracts are fixed) and `test_teach_recorded_migrations.py:209`, which pins the branch as valid (not my test). Implementing a producer would be gold-plating. → REQUEST R-3 / ledger P3. | — | Ledger |
| DEV-15 | P3 | `devices/jobs.py` is at 498/500 LOC and `ai/trial_runner.py` at 500/500. | Not touched by this patch (no growth). My new logic went into `jobs_transitions.py` (267 LOC). → ledger P3 (split `create_runless` / `to_wire` into `jobs_runless.py`, and the trial evidence wiring out of `trial_runner`). | — | Ledger |
| DEV-16 | P3 | Each GC pass re-ran `create_probes` for a firing that had already been checked. | `_firing_checked` (a probe row for `(tenant, workflow, firing_at)` exists) skips the firing in the sweep. The at-firing re-assert still runs `create_probes` in full (once per firing, idempotent). | `test_a_re_sent_tick_does_not_recompute_the_targets` | ✅ |

## Files changed (all within the PE area)

- `services/runtime/devices/jobs_transitions.py`: requeue guard (DEV-1); `_degrade_overdue` → `_settle_runless` (DEV-2).
- `services/runtime/devices/runless_results.py`: docstring invariant.
- `services/runtime/devices/session_probe.py`: `_DEGRADED_RESULT` (timeout → offline); `ingest` returns offline ids; `RUNNER_SQL` plus the `workflow_runner` rewrite (DEV-13).
- `services/runtime/devices/login_notice.py`: `_NOTICE_OWED_SQL` (DEV-11); `owed_probe_notices` (DEV-2 outbox); `probe_notice_for_firing` and `supersede_probe_task` (DEV-5).
- `services/runtime/devices/replay_test.py`: owner-scoped `_param_set_row` (DEV-3); `session_of` (DEV-12); `get` re-reads after lifecycle (DEV-2).
- `services/runtime/devices/step_recordings.py`: `EDITABLE_STEP_FIELDS` and `_kept_step` (DEV-8); `recording_in_tenant` returns the owner columns (DEV-4).
- `services/runtime/devices/replay_payload.py`: `account_checks` only (DEV-10). The relative-date lines are untouched.
- `services/runtime/session_scheduled_gate.py`: `_schedule_rows(tenant_ids)` plus the shared runner; `_sweep_row` isolation; `_firing_checked`; notice drain; `_fired_schedule` (DEV-6/13/16/2).
- `services/runtime/activities/edge_dispatch_kinds.py`: `on_awaiting_login` de-dup with the probe (DEV-5).
- `services/api/_devices_internal.py`: `_apply_report` in `asyncio.to_thread` (DEV-7).
- `services/api/routes_device_test_replays.py`: `require_recording` (DEV-4); `_require_replay_owner` (DEV-12).
- `services/api/routes_device_recordings.py`: attach uses `require_recording` (DEV-4). 390 LOC, within the 400 budget.
- `services/api/_device_recording_access.py`: **new**, 42 LOC (DEV-4).
- `services/api/routes_devices.py`: waiting list `run_id IS NOT NULL` (DEV-1).
- `services/tests/test_teach_rec_pe_review.py`: **new**, 16 tests, 417 LOC.

Not touched: gateway (`services/edge-gateway/**`) and extension (`apps/cowork-extension/**`). No DEV fix needed a host-side change, so no cargo or npm gates were required.

## Contracts / shapes

- No HTTP shape changed. New refusals use existing codes: retry of a run-less job → 409 `conflict`. A foreign param row → the existing 422 `param_invalid`. A foreign provisional recording → 404. A step-list field rewrite → the existing 422 `recording_invalid` (reason `format`). An empty account-check value → 422 `param_missing` (test replay) / non-retryable `EdgeRecordingUnusable` (run), both through the existing mappers.
- `device_session_probes.result` vocabulary is unchanged (`offline` already exists). No migration.

## Tests (PG :5434, `-n 0`, worker `teach_pe`)

- New file: **16 passed**.
- Mutation check (`scratchpad/pe_mut/mut.py`, each fix reverted in place then restored): DEV-1, 2, 3, 4, 5, 6, 7, 8, 10, 11, 12, 13, 16 → **all red** (13/13).
- Gate set (test_teach_rec*.py + test_teach_recorded*.py + test_de_*.py + test_edge*.py + every test importing a changed module, 107 files): see the result line appended below.
- `ruff check` on every changed file: clean. Budgets: every changed file is under budget (largest: `_devices_internal.py` 434/500, `routes_device_recordings.py` 390/400).

## Decisions (for spec §Design "Autonomous Decisions")

- AD-PE-1: DEV-9, the text above.
- AD-PE-2: an expired `session_probe` job settles `offline` (not `error`): a check that nobody answered before its deadline means the machine was not there, and the person is told. Probe notices are sent from the probe sweep's outbox, at most once per reason.
- AD-PE-3: owner of a provisional recording whose teach session no longer exists = `recorded_by`.
- AD-PE-4: a step-list save may change only `effect` and `submits` of a kept step (plus delete and reorder).

## REQUESTS TO OTHER OWNERS

- **R-1 (devices_gc owner / orchestrator):** `services/api/devices_gc.py:90-91` should pass the reaper's tenant list through: `lambda _c: probe_upcoming_firings(store, tenant_ids=tenant_ids)`, where `tenant_ids` is the `reap_once` argument (`None` ⇒ all). This completes DEV-6's "`reap_once(tenant_ids=…)` is ignored". The runtime side is done.
- **R-2 (session_runner_gate owner):** `session_runner_gate.schedule_run_actor` (the identity a scheduled run's device jobs use) still has its own runner rule: latest `workflow_schedules.created_by`, else `workflows.created_by`, ignoring `owner_sub`. It should read `session_probe.RUNNER_SQL` so that the probed machine's owner is the run's actor. Ledger P3 if not done now.
- **R-3 (contracts owner):** DEV-14. Either narrow `edge-job.schema.json` `probe_id` / `run_id` descriptions and `migrations/edge_jobs_teach_kinds._LINKAGE_CHECK` (`open_login` ⇒ `probe_id NOT NULL AND run_id IS NULL`) together with `test_teach_recorded_migrations.py:209,220`, or ledger it.
- **R-4 (recording_versions owner):** `routes_recording_versions.load_caller_recording` could reuse `_device_recording_access.require_recording` (one owner rule). Today it 404s an orphaned provisional recording, where `require_recording` falls back to `recorded_by`. P3.

## Debt for the ledger (orchestrator writes TD ids)

- P3: DEV-9 multi-machine probing, if B wants it (AD-PE-1).
- P3: DEV-14 (R-3).
- P3: DEV-15 size: split `devices/jobs.py` (498) and `ai/trial_runner.py` (500).
- P3: R-2 runner rule in `schedule_run_actor`.
- P3: the other `_devices_internal` handlers (`lease_job`, `ack_frame` …) also run sync DB I/O in `async def`. These calls are light, single-row, and not changed here. A thread-offload sweep of the internal router would make the pattern uniform.

## Versions

No new dependency. Libraries used as already pinned: `croniter`, `zoneinfo` (stdlib), `psycopg`, `prometheus_client`. Context7 was not needed (no new API surface). `asyncio.to_thread` is stdlib (3.9+; the repo runs 3.12).

## Gate result (appended after the run)

Gate set, 107 files, PG :5434, `-n 0`: **1549 passed, 9 failed** (369 s). None of the 9 failures is in a device file. Their causes are in other areas, not proven against a clean baseline (I did not stash, because the worktree is shared):
- 7 failures are composer tests (`test_teach_rec_r2i_wiring`, `r2x_placement`, `r5_placement` ×2, `r6i_consensus` ×2, `s3m_compose`). They exercise `ai/_analysis_grounding.py` / fold, which another agent is editing in this worktree right now. They do not import any module I changed.
- `test_dataset_store_coverage::test_recording_fetch_receipt_reports_parameters_actually_sent_to_replay`: the date value that is sent differs. That is the relative-date resolution in `replay_payload`, owned by PB and in flight. My `account_checks` change only runs for a param that has a `check`.
- `test_session_remediation_revoke_pg::test_a_legacy_row_with_an_unknown_workflow_scope_fails_closed`: a `wsb_scope_identity_check` CheckViolation on the seed insert, a migration constraint outside the device area.
→ The orchestrator should re-run these 9 tests on HEAD once the other patches land, or against a clean baseline.
