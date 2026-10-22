# teach-recorded-workflow-e2e — Senior review (rules §8)

Spec: `docs/specs/teach-recorded-workflow-e2e.html` · Branch `feat/v3-teach-recorded-workflow` @ `d339ccd` ·
Diff `git diff $(git merge-base origin/ci HEAD)..HEAD` (MB `b69feb8`, 477 files, +54.6k/−2.0k; MCP is already in `ci`).
Reviewer: teach_rev1 (senior architect role) + 6 read-only area sub-reviewers (devices, map, notify/events, composer, ui, cowork).

## Pass 1 — 2026-10-22

**Mode: READ-ONLY.** No repo file was edited, because a measurement agent was running lanes in parallel. Findings only; a later pass patches them.
Each finding cites a file:line that a reviewer read. The top P1s were re-checked directly (MAP-1, MAP-3, NE-2, NE-3, CMP-1, CMP-2, CMP-3, UI-1).

**Commands run (no PG, no kind):**
| Area | Command | Result |
|---|---|---|
| ui-v2 | `tsc --noEmit` | exit 0 |
| ui-v2 | vitest | 1157 passed / 132 files |
| ui-v2 | eslint `--quiet` on changed src | 0 |
| BFF | `proxy.test.ts` | 25/25 |
| Cowork host | `cargo test --lib` | 383/383 |
| extension | vitest | 221/221 |
| Cowork | vitest | 177/177 |
| edge-gateway | `contracts_edge_job` | 9/9 |

The PG pytest suites were **not run** in this pass. Some behaviour claims were reproduced with DB-free probe scripts against the branch modules; each finding says when.

**Counts: P0 0 · P1 16 · P2 34 · P3 37.** PLAUSIBLE marks a finding whose runtime path was not executed.

### Findings — P1 (fix before merge)

| ID | Sev | file:line | description | proposed fix |
|---|---|---|---|---|
| MAP-1 | P1 | services/runtime/devices/replay_payload.py:124 (+ recording_params.py:201-206) | Relative dates are resolved when each device job is **sent**, in **UTC** (`validate_params(config, supplied)` gets no `now`/`tz`). They are not resolved per firing in the schedule's zone. Probe: a firing at 2026-11-01 05:00 ICT downloads **September**, not October. Map children resolve one by one, so the rows of one run can straddle a month boundary. Breaks R-12 / D-5. | Resolve relative params **once per run** in the schedule zone (`create_scheduled_run`/`start_run` writes the resolved values or stamps `_resolved_at`+tz into `run_inputs`). `_typed_params` then passes that `now`/`tz`. Test: 1st-of-month 05:00 ICT gives the previous month, and every map child agrees. |
| MAP-2 | P1 | services/runtime/ai/spec_inputs.py:566-583 | `recording_fetch_ops` does not descend into a compiled `kind: map` step. Probe on the test fixture: it misses `rec_wh_stock`. So the R-5 run-start check (`run_param_check`, `POST /runs`, schedule) never validates map-body params. A bad or missing value is accepted, a run row is created, and the failure only shows at child 0. | Use one walker that yields map-body skill templates too, shared by both callers. Test: map body with a required runtime param ⇒ `POST /runs` 422 `param_missing`. |
| MAP-3 | P1 | services/api/routes_recording_params.py:69-99 | `PUT /recordings/{id}/params` rewrites `dynamic_param_config` of an **active (frozen)** recording in place. The docstring says this is intended ("no new version"). But enum lists, defaults, relative values and `required` change what pinned workflow versions and old runs download, which breaks R-11 ("lượt chạy cũ trỏ phiên bản cũ"). The step edit path forks through `copy_on_write`; this path does not. | For `IMMUTABLE_STATUSES`, fork through `recording_lifecycle.copy_on_write` (carry the schema) and return the new version, or answer 409. Test: PUT on an active recording leaves its row byte-identical. |
| MAP-4 | P1 | services/api/routes_recording_params.py:116-129,157-191; callers ui-v2 `wizard/steps/PortalSourceCard.tsx:86`, `wizard/RecordingDatePrompt.tsx:67` | **Second write path.** The legacy v1 POST `/v2/setup/teach/{sid}/recordings/{rid}/params` (2 live UI callers) writes a v1 list over a typed v2 schema. It drops type/format/enum/bind/check/expectations and turns `iterate` params into `runtime`. Every later param-set PUT is then refused. Violates D-5 "one validator, one source". | When the stored config is v2, refuse with 409 or translate through `validate_schema`. Move both UI callers to `PUT /recordings/{id}/params`. Test: a v1 POST on a v2 row keeps its iterate params. |
| NE-1 | P1 | services/runtime/activities/notify_send.py:185-202, 216-244 | The `(run, step)` claim row is committed as `sending` **before** several calls that can raise: MinIO frame read in `run_summary.compute_numbers`, `definition_for_activity`, policy read, `portal_run_link`. On the Temporal retry the step sees `sending` and returns an "ambiguous" **success**. Nothing was sent; the only trace is an audit `notify.send.duplicate`. | Do all pre-send work before claiming. Or catch between claim and `send_text` ⇒ `_settle('failed')` + re-raise; keep `sending` only around the HTTP call. Test: `compute_numbers` raises once ⇒ the retry sends. |
| NE-2 | P1 | services/api/routes_runs_views.py:118-133 (`_run_owner_access`); workflow.py:913 (`initiator="scheduler"`) | The workflow owner of a **scheduled** run has no oversight role, so they get 404 on `GET /runs/{id}/summary` and 403 on the artifact download. Yet the `run_result` card and the FPT Chat link point them there. This breaks the R-14/R-19 scheduled lane. `notify_send._owner_username` already treats the workflow owner as the run owner, so the read and send sides disagree. | Use one "run owner" rule in `_run_owner_access`: the initiator, or the workflow `owner_sub`/`created_by` when the initiator is `scheduler`/`system`. Add a scheduled-run case to the owner test. |
| NE-3 | P1 | services/runtime/teach_events.py:180-209 | The 30-day retention of `teach_session_events` (D-14) is a function only. Grep shows no caller outside tests: no CronJob, no worker or `devices_gc` sweep. The table holds chat content and grows without bound. | Add `purge_expired` to the existing `devices_gc` sweep list (it has a metric), or add a worker CronJob. Note it in §Tasks. |
| CMP-1 | P1 | services/runtime/ai/_analysis_grounding.py:54-56, 101-127 | `is_notify_action`/`fold_notify_actions` move any `system_actions` item with no tool/target_url and a substring match on `NOTIFY_CHANNEL_MARKERS` ("thông báo", "chat", "gửi cho", …) into `notify`. This applies to `device_recording` form submits too, and emits no event. VERIFIED: "Nộp thông báo phát hành hoá đơn trên cổng" ⇒ `system_actions: []`. The write step and its R-13/R-5 approval disappear (silent-wrong; golden-fitted keyword list, S3M 2b). | Fold only the shape that cannot be a write: `access_method` absent or `message`, never `device_recording`/`portal`/`api`. Emit and count an event. Remove the substring list; when it is ambiguous, ask. |
| CMP-2 | P1 | services/runtime/ai/_column_ownership.py:298-319 (+ `_synth_params.py:92,462`) | A key-normalisation `transform` on the reconcile key is removed as a step, and only its **wording** is appended to the reconcile description. `reconcile.params.key_normalize` stays the constant `["trim","upper","strip_leading_zeros"]`, so the person's rule (strip a prefix, map a code, …) never runs, while the card says it does. Golden-driven (R3 group E). | Fold only when the rule maps onto a `KEY_NORMALIZERS` value, and write that value into `params.key_normalize`. Otherwise keep the step or ask. Add a test where an unmappable rule is NOT folded. |
| CMP-3 | P1 | services/runtime/ai/_device_map.py:175-185 (name template), :218-221, :239-241 | Device sources whose names differ only in a trailing ordinal or letter ("… ngân hàng A/B"), or that share an empty `target_url` and the same iterate key, are folded into ONE map that replays ONE recording. This happens at compose time with no proposal card, which contradicts the docstring ("Never name similarity") and `_bound_recording_fold` ("never applied silently"). VERIFIED: two bank sources fold into `iterate{key:"hang"}`. | Route every fold not proven by data through the `map_fold` proposal card (`fold_proposals`); apply it only on acceptance. Never fold on name shape alone. |
| CMP-4 | P1 | services/runtime/ai/chat_requirement_change.py:53-68 | On a session started from an uploaded document, a refine turn re-grounds against `typed_description + turns`, not the document text the analysis was grounded on. `prior=` protects ops only. VERIFIED: an unrelated turn sets notify `requested True→False` and removes the approval gate. | Persist the grounding text (or its instruction lines) on the session and re-ground against it plus the turns. Or carry notify, gates and addresses through `prior`. Add a regression test. |
| CMP-5 | P1 | services/runtime/ai/_compose_sources.py:247-249 → _op_grounding.py:225-235, 383-393 | `regate_rule_ops(headers=<uploaded headers>)` only knows header names. A valid rule on a column created by an earlier derive or rename is re-held as `column_unknown` and turned into a question. VERIFIED. The code comment at :243-245 names this limitation. | Thread the ops' created columns (`columns_after_op`) into `_Known` in analysis order, as the placement code already does. Test: derive → filter with an uploaded sample. |
| CMP-6 | P1 | services/runtime/ai/_analysis_grounding.py:58-74, 166-175 | `PERIOD_PHRASES` is matched by substring in table order. VERIFIED: "3 tháng trước" → M-1, "các tháng trước" → M-1, "tuần trước nữa" → W-1. The comment claiming longest-first is false. Device steps then get a wrong default date range (R-5). | Parse into `relative_date`'s grammar (count + unit + direction). When the phrase has a count or plural marker, ask instead of matching. |
| UI-1 | P1 | services/ui-v2/src/components/runs/runLiveModel.ts:84-85, useRunLive.ts:20-24 ↔ services/api/sse_bus.py:101-102; infra/helm/agentos-api/values.yaml:13 (`replicaCount: 2`) | The run-stream `id` is a **per-pod in-memory counter** that resets on restart. The UI dedupes on `seq <= lastSeq` and resends it as `Last-Event-ID`. After a reconnect to the other pod or a restart, every new `map_item`/`awaiting_login`/`run_result` frame is silently dropped, so the live view freezes (R-16, "nối lại không mất"). | Give run frames a durable per-run seq (DB-backed like `teach_session_events`) and dedupe on it. Or reset `lastSeq` per connection and dedupe by frame identity. Test: lastSeq=57, new connection emits id 3 ⇒ frame applied. |
| UI-2 | P1 | services/ui-v2/src/components/runs/useRunLive.ts:20-24, RunLiveView.tsx:17 ↔ services/api/routes_streams.py:61-68 | Live state is built only from frames after subscribe. The first connect sends no `Last-Event-ID`, the server replays nothing, and no REST call hydrates the waits. A run already in `awaiting_login`, opened from the FPT Chat or inbox link or after F5, shows **no** "Tôi đã đăng nhập" card on Portal (R-16). | Hydrate pending login waits and map progress from REST into the same reducer (or replay from a durable per-run log, as in UI-1). Test: page mounts after the frame ⇒ LoginWaitCard is shown. |
| CW-1 | P1 PLAUSIBLE | apps/cowork/src/ui/useTeachLive.ts:84-98, 105-120 | `stream.current` is set only after `teachSend` resolves, but the host spawns the relay **before** it returns the handle (`ipc_teach.rs:189-193`). Early chunks and `stream_end` are dropped, so Tím's answer is truncated or `busy` sticks until reload. This is a second path beside `api.ts::relayStream` / `liveStream.ts`, which already solve this race. | Use `relayStream` (export it) or the queue-before-handle pattern. Test: end frame arrives before the handle. |

### Findings — P2 (fix this cycle or ledger)

| ID | Sev | file:line | description | proposed fix |
|---|---|---|---|---|
| DEV-1 | P2 | services/runtime/devices/jobs_transitions.py:150-184; routes_devices.py:293; replay_test_ingest.py:142-145; session_probe.py:334-344 | A run-less job (`replay_test`/`session_probe`) that is settled `fail`/`login_required` stays requeue-able. "Tôi đã đăng nhập" re-queues it without its device pin, and a later success is ignored by `ingest` (`WHERE verdict='pending'`), so the evidence contradicts the job. | Refuse `requeue` for `RUNLESS_KINDS` (409), or make the job terminal in `runless_results.settle`. |
| DEV-2 | P2 | services/runtime/devices/session_probe.py:327-344; jobs_transitions.py:114-117 | An expired probe job never settles its probe row, which stays `pending` forever. No notice is sent, and the at-firing re-assert is a no-op (ON CONFLICT). The R-13 early warning is lost silently. | Settle the linked row (`error`/`offline` + notice) when a run-less job expires. |
| DEV-3 | P2 | services/runtime/devices/replay_test.py:124-131 | `_param_set_row` is looked up by `row_key` within the tenant only, not scoped to the session's workflow or step, and has no owner check. | Resolve the row through the session's own workflow/map step, else 404. |
| DEV-4 | P2 | services/runtime/devices/replay_test.py:172-188 vs routes_recording_versions.py:276-294 | A test replay can use a coworker's provisional recording (`skill_id IS NULL`) by id. Nothing checks that the recording is the one bound to `(teach_session_id, step_key)`. | Reuse the `load_caller_recording` owner rule, or require the binding. |
| DEV-5 | P2 PLAUSIBLE | services/runtime/devices/login_notice.py:84-121; activities/edge_dispatch_kinds.py:238-253 | The pre-firing probe notice and the park notice are de-duplicated separately, so up to 2 FPT Chat messages go out per (firing, origin, profile). | On park, reuse a notified probe for (workflow, firing, origin, profile_key). |
| DEV-6 | P2 PLAUSIBLE | services/runtime/session_scheduled_gate.py:203-221 | Only `ProbeError` is caught per schedule. Any other error (bad tz, bad param-set row, DB) aborts the probe sweep for **all** tenants on every pass. `tenant_ids` is also ignored. | try/except per row + `record_error` + continue; pass `tenant_ids` through; poison-row test. |
| DEV-7 | P2 | services/api/_devices_internal.py:390-401; replay_test_ingest.py:92-118 | `async report_job` runs S3 reads and a pandas parse inline while holding `FOR UPDATE` locks. This blocks the event loop, and the S3 reads have no metric (§6.7). | `asyncio.to_thread`, or settle in the background; meter the S3 reads. |
| DEV-8 | P2 | services/runtime/devices/step_recordings.py:179-225; routes_recording_versions.py:349 | Saving the step list keeps the client's step content. Only `seq` membership is checked, so action/selectors/url/value/submits can be rewritten without re-recording. | Rebuild each kept step from the stored version; accept only the editable fields (effect, submits, order). |
| DEV-9 | P2 PLAUSIBLE | services/runtime/devices/session_probe.py:222-234 | The probe is pinned to the owner's freshest device, but the firing's `replay_web` is unpinned. With 2 laptops the probe can say ok on A while the run hits a sign-in page on B. | Probe every capable device, or pin the firing to the probed device; at least record an AD. |
| MAP-5 | P2 | services/api/routes_workflows_schedule.py:351-540 | Schedule create/update/delete write no audit row. R-12 requires "sửa lịch có audit". | `store.audit("schedule.*")` + test. |
| MAP-6 | P2 | services/runtime/map_step.py:378-399 | `expected_parts` / `parts_missing` is only stamped on a merge whose `input_ref` is the map output name as a string. A list `input_ref`, or a non-merge first consumer, gets no fail-closed check. A non-dict op crashes with `AttributeError` (probe). | Fail closed at the collect/interpreter seam on `None` holes; guard the op type. |
| MAP-7 | P2 | services/runtime/workflow_param_sets_store.py:214-251 | `expand_maps_for_run` does not re-validate rows against the body recording's **current** schema. A stale row fails at child *i* after children 0..i-1 already ran. | Run `iterate_schema` + `validate_rows` before any child is scheduled. |
| MAP-8 | P2 | routes_workflow_param_sets.py:105-111; agentos-core.yaml:1234-1235 | The contract says a removed row's isolated profile "is scheduled for deletion". Nothing dispatches that (R-20 / D-7; host-side TD-0907 is Open). | Enqueue the deletion, or correct the contract and ledger it. |
| MAP-9 | P2 | services/runtime/workflow_param_sets_store.py:171-206 | Two concurrent first PUTs: the unique violation surfaces as a 500. | Map it to 409, or `ON CONFLICT` / advisory lock. |
| MAP-10 | P2 | services/api/_teach_activation_extras.py:169-180 | Activation passes form-draft rows to `replace_rows` without `ParamSetRowBody` validation (KeyError/AttributeError ⇒ 500; >50 rows accepted). PLAUSIBLE: rows without `row_key` mint new keys, so the isolated sign-ins are lost. | Validate with the same pydantic models; carry `row_key` back into the form draft. |
| MAP-11 | P2 | contracts/openapi/agentos-core.yaml (no preview path); services/api/_schedule_preview.py:39,104-105; ui-v2 `TeachActivatePanel.tsx:110` | The preview `count` / `firings[]` fields are not in the contract. The teach panel passes no `defaultInputs`, so the preview shows no "tháng trước" dates. | Add the paths to OpenAPI + regenerate; feed `recording_params.workflow_inputs` defaults into the preview. |
| MAP-12 | P2 | services/runtime/run_param_check.py:98-118 | `schedule_now` silently falls back to ICT on error or an unknown zone. It reads the newest `workflow_schedules` row with no tenant or status filter. | Take the zone from the firing's schedule args; fail loud on an unknown zone. |
| NE-4 | P2 | notify_send.py:245-256; fptchat/client.py:312-317; notifications/service.py:195-200 | A FPT Chat **timeout** becomes `failed`, so the step retries and may send a duplicate. This contradicts the module's own at-most-once rule and R-15. | Treat timeout/transport errors as `ambiguous` (no retry); retry only on a definite refusal. |
| NE-5 | P2 | notify_send.py:238-241 vs run_summary.py:233-266 | `run_summaries` is written after the run succeeds, so the mid-DAG notify never sees the verified narrative and recomputes the numbers. Drift from D-12 ("tóm tắt đã qua guard"). | Record it as an AD (numbers only in FPT Chat), or send from the end-of-run hook. |
| NE-6 | P2 PLAUSIBLE | services/runtime/teach_events.py:73-95; ui-v2 teachLiveReducer.ts:76-79,106-107 (= UI-4) | `chat_turn`/`card` payloads are identity-masked when stored and published. The other door shows the masked (or empty) text live and the raw text after reload. The card's `object_key`/`name` may be masked. The contract claims tokens and passwords are scrubbed, but only identity masking is applied. | Treat a live `chat_turn` as a reload signal; leave code-built cards unredacted; align the contract wording. |
| NE-7 | P2 PLAUSIBLE | routes_teach.py:157-166; _teach_activation_extras.py:184-239; workflow_versions/publish.py:83-101 | Extras are not gated at activation (AD-S1I-4). With no guarded approval upstream of notify, every run-start pin then fails `approval_required`: activation succeeds and every run is refused. Param sets and recipients are written in separate transactions. | Refuse extras at activation (or compose the approval) when `extras_approved` is false; write both in one transaction. |
| CMP-7 | P2 | _analysis_grounding.py:296-297 | Notify evidence is a bare substring ("chat", "thông báo", "nhắn") anywhere in the instruction lines, so "thông báo lỗi nếu thiếu file" or "chatbot" counts. A golden-fitted keyword list. | Evidence = the quote or an address the person wrote. |
| CMP-8 | P2 | _analysis_grounding.py:325-328; _source_adapter.py:70-71; _device_source.py:143-145 | Address provenance is uneven. `target_url` is checked against the whole text (pasted data included). The `url` alias and `system_actions[].target_url` (device **writes**) are not grounded. The host match is a substring test (`a.vn` in `data.vn`). | Check `said` only, ground every address through one function, compare hostnames exactly. |
| CMP-9 | P2 | _job_analyzer_schema_parts.py (0cf9f65, 896a3c3) | Rounds 2 and 6 added instructive prose to tool-schema descriptions, which the model reads. This is not recorded as an exception to B's "no prompt-text tuning" directive. | Record an AD or get B's sign-off; keep descriptions definitional. |
| CMP-10 | P2 | process: _handoff R2X:44-48; test_teach_rec_r2x_placement.py:166,231,260 | The golden is no longer held out (§7.3): six rounds were measured on the same 23 cases, and fixer tests reproduce golden shapes. strict went 0.04 → 0.78 with ±0.1 variance. | Have an independent agent write a NEW held-out set (≥ 20, synthetic) and report strict on it separately before claiming R-2. |
| CMP-11 | P2 | _analysis_consensus.py:55-59,75-94; job_analyzer.py:356 | Consensus k=3 by default: 3–12 LLM calls per analysis. The knob `analyzer.consensus_samples` has no Portal admin UI (memory: admin UI for config). One shared `LLMService` is used from 3 threads; thread safety is unverified. | Add the key to the admin config UI with audit; measure the cost delta; check thread safety. |
| CMP-12 | P2 PLAUSIBLE | _text_provenance.py:68-74,94-98 | The CSV-row heuristic can classify prose list lines ("Gửi cho: an, bình, chi") as data, which drops their requests (`quote_in_data`). | Require consistent cell counts or typed cells; add negative tests. |
| UI-3 | P2 | ui-v2 lib/notifyRecipientsApi.ts:48-64, lib/teachParamSetApi.ts:31-55; docs/guide/*.html | There is no post-activation editor for per-workflow recipients or param sets. The clients have no production caller (TD-0957, P3). Both guides tell users to "edit later on the workflow page", which does not exist. Scope gap of a Must R (R-15 / R-7). | Build the workflow-page editor, or mark ❌ in §Tasks, fix the guides and raise TD-0957 to P2. |
| UI-4 | P2 | (see NE-6) | Cross-door chat text differs live vs after reload. | (see NE-6) |
| UI-5 | P2 PLAUSIBLE | ui-v2 useTeachSession.ts:295-318; teachApi.ts:457-470 | Activate is sent without `draft_version`, so the other door's last edit can be activated unseen (D-13 covers PATCH only). | Send `draft_version` on activate ⇒ 409 `draft_version_stale`; update the contract. |
| UI-6 | P2 | ui-v2 components/admin/NotifyRecipientDomainsPanel.tsx:45-47,98-101 | Save is enabled while loading or errored and the text resets on tenant switch, so it can PUT `domains: []` and wipe a tenant override. | Disable Save unless `isSuccess`; keep the text until data arrives. |
| CW-2 | P2 PLAUSIBLE | apps/cowork/src-tauri/src/profiles.rs:179-197; bridge.rs:349-367,127-139 | A connection the host cannot identify (no or unknown `--user-data-dir`, `ps` failure, hello timeout) maps to the **Default** slot and evicts the live default connection. A one-shot default job (R-20a) can then run inside a row's isolated profile. This fails open, not closed. | Unknown dir ⇒ an unserved slot; hello timeout ⇒ refused; never evict a live Default. |
| CW-3 | P2 | infra/docker/api.Dockerfile:53 (`COPY scripts`); `.dockerignore` | `scripts/e2e/mock_sites` (fixture passwords and captcha codes, FPT Chat stub) ships in the production API image. Inert but should be excluded. The COPY predates this branch. | Add `scripts/e2e/` to `.dockerignore`. |
| CW-4 | P2 | apps/cowork-extension/src/replay.ts:222-232 vs 257-262 | In test mode the `isTestStop` return comes before `runAccountChecks`. An account check bound at or after `stop_before_seq` is skipped, and the test still reports PASS (R-6 "kiểm tài khoản"). | Refuse unreachable checks up front (`account_check_unreachable:<seq>`), host or server. |

### Findings — P3 (fix if convenient)

| ID | file:line | description · fix |
|---|---|---|
| DEV-10 | devices/replay_payload.py:282-298 | `account_checks` emits `expected:""` for an empty check param, so it fails late on the machine. Raise `param_missing` at send. |
| DEV-11 | devices/login_notice.py:43-58 | An offline notice claims `notified_at`, so the later `login_required` message is never sent. Claim per reason. |
| DEV-12 | routes_device_test_replays.py:121-125,161-165 | Settle-on-read runs before the owner check. Check ownership first. |
| DEV-13 | session_probe.py:122-132 vs session_scheduled_gate.py:156-159 | Two "runner" definitions; `LIMIT 1 ORDER BY s.id` may pick the wrong schedule. Use one helper and pass the firing schedule id. |
| DEV-14 | edge-job.schema.json `probe_id`; migrations/edge_jobs_teach_kinds.py:45 | `open_login`+`run_id` linkage has no producer. Implement it or narrow the CHECK and the description. |
| DEV-15 | devices/jobs.py 498/500, ai/trial_runner.py 500/500 | At budget. Split before the next edit. |
| DEV-16 | session_scheduled_gate.py:209 | `create_probes` recomputes targets up to 6× per firing. Skip when a probe row exists. |
| MAP-13 | map_step.py 500/500; spec_workflow.py 1051 = ceiling | At budget/ceiling. Move `publish_map_item` out. |
| MAP-14 | map_step.py:208-213 | `over.param_set_id` is compiled but unused by expansion. Drop it or document it. |
| MAP-15 | workflow_param_sets_store.py:207-209; routes_recording_params.py:90-91 | Read-back SELECTs have no `tenant_id` predicate. Add it. |
| MAP-16 | map_step.py:303-308 | Only direct dependents get `${map.out}` rewritten (PLAUSIBLE unresolved ref for 2-hop consumers). |
| MAP-17 | temporal_schedule.py | Overlap SKIP relies on the Temporal default and sends no notice. Set it explicitly + notice (ledgered as D-3). |
| NE-8 | routes_notify_recipients.py:123-130 | GET writes owner rows. Move it or document it. |
| NE-9 | notify_send.py:185-195,67-79 | Keycloak admin HTTP call while the claim transaction holds a row lock. Resolve first. |
| NE-10 | routes_admin_notify_policy.py:82-83 | Audit without `tenant_id=`. Pass it. |
| NE-11 | _teach_activation_extras.py:191 vs 213 | `definition` vs `definition_json` for one field. Unify. |
| NE-12 | routes_run_summary.py:38-40 | The GET backstop runs the LLM narrative in the API request thread. Backstop the numbers only. |
| CMP-13 | _op_grounding.py:104-111 | `…` quote segments match unordered and can be 1 word. Require ≥ 2 words, in order. |
| CMP-14 | _analysis_consensus.py:33-35,258-259 | The order-independence claim is false for the "added" donor. Pick by digest. |
| CMP-15 | _chain_normal_form.py:111-117 | Fusion builds skills after `op_to_skill` (second path); `_replace_ref` rewrites any equal string. |
| CMP-16 | ai/llm_service.py:359,378 | At 500 LOC; a parameter was packed onto one line to fit. Split. |
| CMP-17 | chat_requirement_change.py:64 vs job_analyzer.py:409 | Recipient policy without `owner_emails` on refine. Pass the owner email. |
| CMP-18 | _column_ownership.py:249; _compose_sources.py:82 | `op_index` mixes two numbering bases in `rule_questions` (`reasons` list vs `reason` str under one key). |
| UI-7 | ui-v2 teachEventsApi.ts:76-83; useTeachEvents.ts:38-42 | `onClosed` (401/403/404) is not wired, so sync silently stops. |
| UI-8 | runLiveModel.ts:96 | `login_resolved` clears all waits; clear by `step_id`. |
| UI-9 | teachRunResultApi.ts:77-78 | Name fallback can download the wrong artifact; MinIO `object_key` is exposed to the browser. |
| UI-10 | TeachRunResultCard.tsx:44-49 | `window.open` after awaits can be popup-blocked silently. |
| UI-11 | RunSummaryCard.tsx vs TeachRunResultCard.tsx | Two renderers of `RunSummary` (DRY). Extract one component. |
| UI-12 | docs/guide/agentops-user-guide.html | EN guide cites a non-existent route `/builder/agents/:agentId/recording-studio`. |
| UI-13 | pages/WorkflowRun.tsx:110-131 | Indentation. |
| UI-14 | wizard/schedule/SchedulePicker.tsx:44-52 | Preview POST on every keystroke. Debounce. |
| CW-5 | cowork src-tauri profiles.rs:44-46; job_kinds.rs:12-13 | Doc says `profile_missing` is *failed*; the code reports *degraded*. Fix the comments. |
| CW-6 | cowork-extension/src/probe.ts:56-61 | A failed probe leaks a background tab. Remove it in `catch`. |
| CW-7 | job_kinds.rs:192-194; runtime.rs:462-472 | Refused `replay_test` uploads no report, contrary to the doc. |
| CW-8 | profiles.rs:144-150 | `create_dir_all` then chmod 0700 (window + symlink follow). Use `DirBuilder.mode(0o700)` + symlink check. |
| CW-9 | apps/cowork/src/ui/CoworkApp.tsx:156 | `.catch(() => {})` swallows the deep-link error. Surface it. |
| CW-10 | cowork-extension replay.ts:101-106 | Design note: no-submit in test relies only on the server `stop_before_seq`. Optionally refuse a `submits:true` step in test mode when it is absent. |
| REV-1 | scratchpad `spec.txt` (common.md) | Process: the shared plain-text spec copy named in common.md is now a different spec (v3-identity-access-layer). Sub-agents must read the HTML spec. |

### Scope ✅/❌ per requirement

| R | Status | Evidence / gap |
|---|---|---|
| R-1 two doors, one session | 🟡 | ✅ `routes_teach_events.py` seq + Last-Event-ID + owner 404 (`test_seq_is_gapless…`, `test_events_route_is_owner_only`); Portal `useTeachEvents` → `teachReducer` (INV-1 pinned by `teachInv1.test.ts`); Cowork deep link `ipc_links.rs:198-224`; draft 409 (`test_patch_with_a_stale_draft_version_is_409`). Gaps: CW-1, UI-4/NE-6, UI-5. Lane 2 s criterion not re-run in this pass. |
| R-2 composer ⇒ full DAG, golden ≥ 0.9 | ❌ | Last strict 0.61/0.78 (R6I §4/§7) < 0.9; golden no longer held out (CMP-10); silent-wrong folds CMP-1/2/3/4. Guard surface registered (`guard/__init__.py`, `test_guard_surfaces.py`). |
| R-3 step list | ✅ | One `StepEditorTable` with two hosts; noise suggestions `devices/step_noise.py`; `recording_invalid` on submit removal; INV-2 grep clean. Gap: DEV-8. |
| R-4 read/write + submit point | ✅ | `StepTeachCells.tsx`, `write_commit_point`, `mcp_gate.py` diff. Fingerprint invalidation was not re-traced in this pass. |
| R-5 typed params | ❌ partial | ✅ `recording_param_checks.py`, `validate_params`, typed run form (`WorkflowRun.typed.test.tsx`, name-guess removed). ❌ MAP-1 (UTC at send), MAP-2 (map bodies unchecked), MAP-4 (second write path), CMP-6. |
| R-6 test replay | ✅ (unit) | Run-less `edge_test_replays`, no `runs` row (`test_a_test_replay_queues_a_replay_test_job_and_creates_no_run`), diff, screenshot, host `test_replay.rs`. Real host + extension not E2E (lane uses a simulated host, TD-0973). Gaps: CW-4, DEV-1. |
| R-7 map fan-out | ✅ with gaps | `map_step.py` compile/expand, stable `__device[i]` ids, `PartsMissing`, generic warehouse fixture. Gaps: MAP-6, MAP-7, MAP-9. |
| R-8 human login, no password | ✅ | `account_checks` → `account_mismatch`, values never reported; mock log silenced; lane Z-scan. Gaps: CW-4, DEV-10. |
| R-9 rules by chat | 🟡 | `teach_rule_check.py`/`teach_rule_tool.py`, op gate holds vague rules. Gaps: CMP-5 (valid rules held), residual tc18/tc21. |
| R-10 dry-run gate | ✅ | `trial_device_evidence.py` pass/missing/stale wired in `trial_runner.py:436-441`; FE `deviceEvidenceProblem` (`teachDeviceGate.test.ts`). |
| R-11 skill + workflow versions | ❌ partial | Step save = new version (`recording_lifecycle`), publish gate. ❌ MAP-3 (params mutate an active recording). |
| R-12 schedule as data | ❌ partial | One preview `_schedule_preview.py` + `SchedulePicker`. ❌ MAP-1, MAP-5 (no audit), MAP-11, MAP-17. |
| R-13 pre-firing probe | ✅ with gaps | `session_probe.create_probes` + unique index, `devices_gc` sweep, `login_notice` de-dup, `login_timeout` (`test_teach_rec_probe.py`). Gaps: DEV-2, DEV-5, DEV-6, DEV-9. |
| R-14 run result | ❌ (scheduled) | Deterministic numbers, verifier + `check_output` fail-closed (`chk_run_summaries_narrative_held`), card push. ❌ NE-2 (scheduled-run owner locked out). |
| R-15 FPT Chat send | 🟡 | `notify` no longer noop (`test_specless_notify_compiles_to_the_send_activity_not_noop`), owner default, L3 extras, domain policy, audit, metrics. Gaps: NE-1, NE-4, NE-7, UI-3. |
| R-16 live run in both doors | ❌ | Frames `map_item`/`awaiting_login`/`run_result` validated (`run_frames.py`). ❌ UI-1 (pod-local ids), UI-2 (no hydration on open/F5). |
| R-17 no per-case | ✅ (names) | No `tax|hoadon|reconciliation` in new production names (grep, all areas); generic lane 53/53. Note: CMP-1/3/6/7 are golden-fitted heuristics (handled as P1/P2 above). |
| R-18 observability | ✅ | D-17 metrics present (`agentos_notify_send_total`, `agentos_fptchat_*`, `agentos_run_summary_total`, `agentos_teach_events_subscribers`, probe/test-replay/map counters); audit per send. Gap: DEV-7 S3 reads unmetered. |
| R-19 outcome (T-real) | ⬜ | Not started (T-15). |
| R-20 browser profiles | ✅ with gaps | `profile_key` = sha256 of ids (`map_step.py:97-105`), `profile_missing` before queue, 0700 dirs, no fallback (`profile_unavailable`). Gaps: CW-2 (fail-open default slot), MAP-8 / TD-0907 (no automatic delete). |

### Boundary table

| Contract | Side A | Side B | Match |
|---|---|---|---|
| EdgeJob wire (+ kinds, profile, test_replay_id, probe_id) | `devices/jobs.to_wire`, `profiles.normalise_profile` | `edge-job.schema.json` → gateway `EdgeJob` (deny unknown) → host `profiles::job_profile` | ✅ (round-trip tests 9/9; host refuses default+key) |
| host ↔ extension `replay.start/done`, `probe.start/done` | `job_kinds.rs`, `test_replay.rs` | `host-input.ts`, `replay.ts`, `probe.ts` | ✅ (semantics: CW-4) |
| bridge.hello slot routing | relay `bridge.rs::run_bridge` | `serve_registered` | ⚠ CW-2 |
| DeviceTestReplay / Create | `replay_test_ingest.row_view`, route pydantic | OpenAPI + `deviceTestReplayApi.ts` | ✅ (minor length/nullable deltas, P3) |
| Teach session events SSE | `routes_teach_events._frame` | OpenAPI `TeachSessionEvent`; ui-v2 `teachEventsApi`; Cowork `teachLive.ts` | ✅ shape · ⚠ redacted content (NE-6) |
| Run SSE frames | `run_frames.py`, `sse_bus` ids | OpenAPI Run*Event; `runLiveModel.ts`; Cowork `runLive.ts` | ✅ shape · ❌ id semantics (UI-1) |
| PATCH draft `draft_version` 409 | `routes_teams_drafts.py:394` | `teachApi.isDraftVersionStale` | ✅ (activate not covered: UI-5) |
| Typed param schema | `recording-param-schema.schema.json`, `recording_param_checks` | `recordingStepsApi.ts`, `paramRules.ts`, `runFormModel.ts` | ✅ · ❌ legacy v1 POST (MAP-4) |
| Map DSL ↔ run-start param walker | `map.body.skill.config` | `spec_inputs.recording_fetch_ops` | ❌ MAP-2 |
| Schedule tz ↔ replay send | `workflow.py:822 now_local` | `replay_payload._typed_params` (UTC) | ❌ MAP-1 |
| Schedule preview | `_schedule_preview.py` `count`/`firings` | `scheduleModel.ts` | ⚠ not in OpenAPI (MAP-11) |
| WorkflowParamSet / NotifyRecipientList | store `_shape`, routes | OpenAPI + ui-v2 clients | ✅ (clients unused: UI-3) |
| RunSummary / download | `run_summary._public`, `routes_runs_views` | `teachRunResultApi.ts` | ✅ shape · ❌ scheduled-run access (NE-2) |
| reconcile key rule → executor | `_with_key_rules` (description only) | `operations/reconcile.py` `params.key_normalize` | ❌ CMP-2 |
| device source address | `ground_analysis` checks `target_url` | `_source_adapter` reads `target_url` or `url` | ❌ CMP-8 |
| notify text → FPT Chat | `run_summary.summary_text` | `FPTChatClient.send_message(user_emails)` | ✅ |

### Technology freshness

No new third-party dependency was added in any area: no `package.json`/lockfile/`Cargo.toml`/requirements change. All six reviewers checked this. Existing pins (temporalio 1.30, fastapi 0.115, vite 7, @playwright/test 1.60) are as recorded in spec D-18; their upgrades are ledgered (T-13). Not re-resolved in this pass.

### Must-answer (§8.2.5)

- **(a) Symptom patches / special-case lists: YES (P1).** Golden rounds 1–6 left keyword and shape lists that rewrite the analysis silently: CMP-1 (channel words turn a write into notify), CMP-2 (key rule kept as wording only), CMP-3 (name-template fold), CMP-6 (period phrase table), CMP-7. The rest of the composer work (provenance, the op gate as data, column-ownership placement, normal form, consensus) is a generic harness tier.
- **(b) Drift: minor.** These items do not trace cleanly to the spec:
  - Schema-description prose added without an exception to B's directive (CMP-9).
  - The L3 gate moved from activation to version pin (AD-S1I-4, not in D-12; NE-7).
  - The narrative is absent from FPT Chat (NE-5).
  - `open_login`+`run_id` contract surface has no producer (DEV-14).
  - The guides promise a workflow-page editor that does not exist (UI-3).
  - `over.param_set_id` is compiled but never used (MAP-14).
- **(c) Unconfirmed symbols: none invented.** Every cross-module symbol the reviewers checked exists. Docstrings claim behaviour the code does not have: CMP-2 (`key_normalize` applies the rule), `runless_results.py:3` ("cannot disagree", DEV-1), CW-5.
- **(d) Canonical path / template: mostly followed.** One validator, one send path, one profile normaliser, one RLS helper, the notifications service, the `LLMService` gateway, `op_to_skill`, `teachReducer`, `lib/http` + `lib/sse`. Exceptions where a second path sits beside the canonical one: MAP-4 (v1 params write), MAP-3 (bypasses `copy_on_write`), CW-1 (stream relay), CMP-15 (post-hoc fusion), UI-11 (two summary renderers), NE-2 (two "run owner" rules).

### Verdict — Pass 1

**NOT READY (CHƯA SẴN SÀNG).**
- **No P0.**
- **16 P1 are open.** The two worst groups:
  - Silent-wrong composer folds: CMP-1/2/3/4.
  - Scheduled-run correctness: MAP-1 (wrong month), NE-2 (owner locked out), UI-1/UI-2 (live view and login button lost).
- **Scope gaps:**
  - R-2 golden < 0.9 and no longer held out.
  - R-5, R-11, R-12, R-14 and R-16 are partial.
  - R-15 has no post-activation editor.
  - R-19 has not started.

Next pass:
1. Patch the P1s at their generic tier, each with a test that goes red when the fix is reverted.
2. Ledger the P2/P3 items not fixed (the orchestrator writes TD rows from TD-0900+).
3. Run PG tests for the touched areas.
4. Re-run `teach_recorded` + the generic lane.
5. Re-review (Pass 2).

## Pass 2 — 2026-10-22

Reviewer: teach_rev2 (senior architect role, patch authority, only agent editing). Branch HEAD `4edb98c`
(patch commit on top of `d339ccd`); delta reviewed = `git diff d339ccd..HEAD` (193 files, +8.0k/−1.3k) plus the
patch handoffs `…-review-patch-{done,teach_pa,pb,pc,pd,pe}.md`. No kind, no commit. PG tests on :5434, `-n 0`,
worker `teach_rev2`.

### 1. Pass-1 findings — re-verified (code read + test run)

All 16 P1 are **fixed** at a generic tier; none reopened. Re-checked by reading the fix and running its test:

| ID | Fix verified at | Test (run in this pass) |
|---|---|---|
| MAP-1 | `run_param_check.param_clock/clock_of/run_start_clock`; frozen `_param_clock` at both doors (`workflow.create_scheduled_run`, `_run_start_service.build_run_inputs`, `intent/dispatch._stamp_param_clock`); client value dropped | `test_teach_rec_pb_clock.py`, `…pi_dispatch.py` ✅ |
| MAP-2 | `map_step.skill_steps` used by `spec_inputs.recording_fetch_ops` | `test_teach_rec_pb_*` ✅ |
| MAP-3 / MAP-4 | `PUT /recordings/{id}/params` forks via `copy_on_write(param_config=…)`; v1 POST merges (`merge_v1_params`), frozen ⇒ 409 | `test_teach_rec_pb_routes.py` ✅ |
| NE-1 / NE-4 | `notify_send`: prepare (bounded jittered retry) → claim → send → settle; timeout ⇒ `ambiguous`, never re-sent | `test_teach_rec_pc_notify.py` ✅ |
| NE-2 | one `run_owner` rule (sender + `_run_owner_access` + `store.list_runs`) | `…pc_streams`, `…pi_dispatch` ✅ |
| NE-3 | `devices_gc.reap_once` sweeps `teach_events` + `run_stream_events` (metered) | `test_devices_gc.py` ✅ |
| CMP-1…6 | keyword list removed; key rule → `key_normalize` or asked; name-shape fold removed (AD-PA-3 keeps same written address + declared keys); `prior=` carries grounded facts; created columns in regate; `_period_grammar` | `test_teach_rec_pa_{grounding,compose}.py` ✅ |
| UI-1 / UI-2 | durable `run_stream_events` (seq per run, commit-ordered via counter-row lock) + `drain_durable`; clients read from `0`, dedupe per connection | `…pc_streams.py` ✅ (FE suites: PI numbers, FE not touched here) |
| CW-1 | `useTeachLive` on `liveStream.followOnce` | Cowork vitest (PI: 180/180) |

P2 status: fixed — DEV-1…8, DEV-10…13, DEV-16, MAP-5…7, MAP-9…12, MAP-14…16, NE-5 (AD-PC-1), NE-6, NE-7, NE-8…12,
CMP-7, CMP-8, CMP-12…14, CMP-17, CMP-18, UI-3 (+ typed columns), UI-4…14, CW-2…9, DEV-14 (narrowed).
**Still open (ledger, unchanged reasoning):** MAP-8 (no server→machine profile delete; contract text corrected),
MAP-17 (overlap skip ineffective by construction), CMP-10 (golden not held out), CMP-11 (consensus knob: no admin UI,
cost unmeasured), CMP-15/16, DEV-9 (AD-PE-1, B decision), DEV-15. CMP-9 = AD-PA-1 (B sign-off pending).

### 2. New findings in the delta

| ID | Sev | file:line | description | action |
|---|---|---|---|---|
| REV2-1 | **P1 (security)** CONFIRMED | `services/runtime/ai/activate_flow.py:524` (schedule INSERT) ↔ `devices/session_probe.py:128` `RUNNER_SQL` ↔ `session_runner_gate.schedule_run_actor` | The ledger P2 is confirmed and raised. Activation stored `workflow_schedules.created_by = supervisor` — free text from the activate body (`routes_teams_activate.py:247`, `body.supervisor`). `RUNNER_SQL` reads `s.created_by` FIRST, and since PI R-2 that is also the identity a scheduled run acts for (BYOT vault `on_behalf_of`, edge job user scope) and the machine probed before a firing. A person activating could type another user's username as "người giám sát": the scheduled run would act with THAT user's bound sessions / machine. | **Fixed:** the schedule row stores `created_by or supervisor` (the caller's JWT username; supervisor only for legacy callers without it), the same rule as `workflows.created_by`. Test `test_teach_rec_rev2.py::test_a_schedule_acts_for_the_activating_caller_not_the_supervisor_text` (RED when reverted — checked). |
| REV2-2 | **P1 (silent-wrong)** CONFIRMED | `services/runtime/ai/_rule_params.py:_filter` (AD-PI-2) ↔ `_job_analyzer_schema_parts.RULE_EVIDENCE_SCHEMA` | The PI compile-or-ask compiled every `filter` rule as `keep_rows`, but the analyzer contract never told the model a filter's direction. "bỏ hoá đơn huỷ" is as validly `eq hủy` (rows to remove) as `not_contains hủy` (rows to keep); the lane fixtures happen to use the second. A model answer in the first form would KEEP only the cancelled rows and drop everything else, which inverts the result with no question asked. | **Fixed at the contract (Context + Validation):** `RULE_EVIDENCE_SCHEMA.keep` (boolean, one-line definitional: "filter only: true = keep the rows that match, false = remove them"); `_op_grounding._from_mapping` carries `keep`; `_filter` compiles `keep_rows`/`drop_rows` by it and **asks** (`rule_not_executable`) when it is absent or not a boolean. The consensus key includes `keep`, so two samples with opposite directions never merge. Fixtures/tests whose filters mean "keep" now say so. Tests `test_teach_rec_rev2.py::{test_a_filter_rule_compiles_only_in_its_stated_direction, test_a_filter_without_a_direction_is_asked_not_composed, test_the_rule_contract_offers_the_filter_direction}` (2 RED when reverted — checked). AD-REV2-1 below; affects R-2 (see §4). |
| REV2-3 | P3 | `services/runtime/workflow.py:824` | The frozen run clock is the activity's wall clock (`schedule_now`), not the Temporal firing's scheduled time. A firing delayed across midnight on a month boundary (worker down at 23:59 on the 31st) resolves the next month. | Ledger: take the `TemporalScheduledStartTime` search attribute when present. |
| REV2-4 | P3 | `services/runtime/activities/notify_send.py` (`_with_retry` → `_prepare`, `send_text`) | Blocking DB, Keycloak and HTTP work runs on the async activity's event loop (pattern predates this branch). | Ledger: `asyncio.to_thread` the prepare and send phases. |
| REV2-5 | P3 | `services/api/routes_runs_views.py:_workflow_owner_of_unattended_run` | Reads `workflows` by id with no tenant predicate. The chain check above gates it when the run has a chain; a legacy chain-less run relies on username uniqueness. | Ledger: add `AND COALESCE(tenant_id,'') = <run tenant>`. |
| REV2-6 | P3 | `services/runtime/run_summary.py:finalize` | The parameter `narrate` is rebound by `from .ai.run_summary_narrative import narrate` inside the function. Correct today (the check runs first), fragile. | Ledger: rename the parameter. |
| REV2-7 | P3 | `activate_flow.py` (`workflow_versions.published_by`, `snapshot_bindings_on_activate(bound_by=)`) + stored rows | Two audit-attribution fields still record the supervisor text. Schedule rows written before REV2-1 still carry the supervisor (pre-go-live; no backfill, AD-REV2-2). | Ledger: attribute both to the caller. |

No other P0/P1 found. Checked with nothing to report:
* **Security and tenancy:** run stream reads are gated by `_assert_run_tenant` before `list_since`; artifacts are opened by id through the permission-checked `/artifacts/{id}/download-url`; `replay_test._param_set_row` is owner-scoped; `require_recording` applies one owner rule; `list_runs` keeps the tenant clause; `owed_probe_notices` / `_schedule_rows` are tenant-threaded.
* **Boundary shapes:**
  * `RunSummary.artifacts{artifact_id,name}`: `run_summary` ↔ chat-card schema ↔ `teachRunResultApi.ts` ↔ Cowork `RunResultView`.
  * Run SSE `id` = durable seq: `routes_streams._run_frame` ↔ `runLiveModel.startRunEpoch` / Cowork `RUN_STREAM_FROM_START`.
  * `run.login_resolved.step_id`: `session_resume` ↔ both reducers.
  * `_param_clock`: server-owned at all three doors.
* **§3:** no new keyword or name heuristics. `_period_grammar` is a closed grammar that refuses ambiguity; `_sample_sources` reads structure only.
* **§6 budgets:** `_op_grounding.py` 500/500, `activate_flow.py` 675/675 (ceiling), `_rule_params.py` 146, `_job_analyzer_schema_parts.py` 395, `_analysis_consensus.py` 353. No env reads added. `ruff check` on the changed files is clean.

### 3. Tests (real numbers, this pass)

* PG :5434 `-n 0`: `test_teach_rec*.py` + `test_teach_recorded*.py` + `test_guard_surfaces.py` + `test_devices_gc.py` + `test_activate_flow.py` (before REV2-2): **739 passed**. After REV2-2: `test_teach_rec*` + `test_teach_recorded*` + `test_coherence_p6b`: **699 passed, 0 failed**. The first run after the change had 9 red: tests whose `filter` rules carried no direction (now `keep: True`, the meaning they encode).
* Every other test file importing `_op_grounding|_rule_params|_analysis_consensus|_job_analyzer_schema_parts|job_analyzer|team_compose|activate_flow` (50 files): **1062 passed, 0 failed**.
* Mutation: REV2-1 1/1 RED, REV2-2 2/2 RED; files restored.
* FE / Cowork / cargo / extension / contracts were not touched in this pass, so they were not re-run. The numbers stand as PI's post-patch run: ui-v2 1176, bff 231, cowork 180, cargo 416, extension 222, contracts-check OK.

### 4. Autonomous decisions (orchestrator → spec §Design)

* **AD-REV2-1 (REV2-2):** a `filter` rule must state its direction (`keep`). A filter without a stated direction is asked, never guessed. The schema field text is one definitional line, under the AD-PA-1 class (B sign-off requested with AD-PA-1 and AD-PI-2, which this supersedes in part). Expected effect on R-2: until the model fills `keep`, some filter steps become `rule_not_executable` questions. **The live golden must be re-run before any R-2 claim.**
* **AD-REV2-2 (REV2-1):** no backfill of existing `workflow_schedules.created_by`. The project is pre-go-live, and a backfill could not tell a supervisor-typed row from a legitimate one. Re-activating or re-saving a schedule writes the caller.

### 5. Scope ✅/❌ per requirement (Pass 2)

| R | Status | Note |
|---|---|---|
| R-1 two doors, one session | ✅ | CW-1, UI-4/NE-6, UI-5 fixed (`draft_version` on activate). |
| R-2 composer ⇒ full DAG, golden ≥ 0.9 | ❌ | Last live measure (final-measure): strict mean **0.674**, lenient 0.902. PA offline re-compose: strict 0.739/0.739. Not held out (CMP-10). PA/PI/REV2-2 change composed teams, so a live re-measure is required. |
| R-3 step list | ✅ | DEV-8 fixed. |
| R-4 read/write + submit point | ✅ | |
| R-5 typed params | ✅ | MAP-1/2/4, CMP-6 fixed; MCP door stamped. |
| R-6 test replay | ✅ (unit) | CW-4 refused at server + host, DEV-1. Real host E2E is still the simulated host (TD-0973). |
| R-7 map fan-out | ✅ | MAP-6/7/9/10/16. |
| R-8 human login, no password | ✅ | |
| R-9 rules by chat | ✅ | CMP-5 fixed; unexecutable / undirected rules asked (PI, REV2-2). |
| R-10 dry-run gate | ✅ | |
| R-11 skill + workflow versions | ✅ | MAP-3 fork. |
| R-12 schedule as data | ✅ with gap | MAP-1/5/11/12 fixed. MAP-17 overlap skip open (ledger). REV2-3 P3. |
| R-13 pre-firing probe | ✅ | DEV-2/5/6/13/16. DEV-9 = AD-PE-1. |
| R-14 run result | ✅ | NE-2 fixed (scheduled owner opens summary and downloads by id). |
| R-15 FPT Chat send | ✅ | NE-1/4/7; post-activation editors (UI-3). |
| R-16 live run in both doors | ✅ | Durable per-run log + replay from 0. A lane re-run is pending for the orchestrator. |
| R-17 no per-case | ✅ | No new production names; golden-fitted keyword lists removed. |
| R-18 observability | ✅ | + `agentos_run_stream_persist_errors_total`, gc sweep labels. |
| R-19 outcome (T-real) | ❌ | Pending B (T-15). |
| R-20 browser profiles | ✅ with gap | CW-2 fail-closed; MAP-8 / TD-0907 open. |

### 6. Verdict — Pass 2

**Code review: 0 P0, 0 P1 open.** Two new P1 (REV2-1 security, REV2-2 silent-wrong) were found and fixed in this pass with RED-when-reverted tests. 5 new P3 are listed for the ledger.

**NOT READY TO SHIP (CHƯA SẴN SÀNG) on scope:**
* R-2: golden < 0.9, the set is not held out, and it must be re-measured live after PA/PI/REV2-2.
* R-19: T-real with B.
* Open ledger P2: MAP-8, MAP-17, CMP-10, CMP-11.

Files changed in this pass (uncommitted):
* `services/runtime/ai/{activate_flow,_rule_params,_op_grounding,_analysis_consensus,_job_analyzer_schema_parts}.py`
* new `services/tests/test_teach_rec_rev2.py`
* filter direction in `services/tests/fixtures/teach_recorded/{,generic_warehouse/}compose_analysis.json` and `services/tests/test_teach_rec_{pi_compose,r2i_wiring,r2x_placement,r4b_normal_form,s3m_compose}.py`

## Pass 3 — 2026-10-22

Reviewer: teach_rev3 (senior architect role, with patch authority, the only agent editing). Branch HEAD is `cfab45b`.
Delta reviewed:
* non-merge commits `b51d655` (held-out fixture), `a7beeea` (F1/F2/F3/FI) and `f23b398` (GA/GB/GC/GI);
* the conflict resolutions of merge `cfab45b` (`git show --cc`: `routes_streams`, `routes_workflows_schedule`, `notify_send`, `activate_flow`, `run_stream_events`, `run_summary`, migration `run_stream_events`, M3 tests).

Read first: the fix handoffs f1/f2/f3/fi/ga/gb/gc and final-measure-2/3/4.

Constraints: no kind, nothing committed. PG :5434, `-n 0`, on a **fresh private template** `agentos_teach_rev3_tmpl` (FI's redirect plugin), dropped afterwards.

### 1. Findings

| ID | Sev | file:line | Description | Action |
|---|---|---|---|---|
| REV3-1 | **P1 silent-wrong** CONFIRMED | `_rule_evidence.py` `_inherit` / `rule_entries` (GB) | GB's sketch-level inheritance gave every listed item every reshape part. A group-by stated once for the aggregate therefore became (a) a filter's second column, (b) a dedupe key, (c) a derive operand. Reproduced with `params_sketch {rules:[…], group_by:[B]}`: `filter A lt` with no operand compiled `keep_rows num(A) < num(B)`; `{type: dedupe}` (whole rows) compiled `dedupe key [B]`; `derive A mul` with one operand compiled `A * B`. Each is a rule nobody stated, composed with no question asked. | **Fixed at the evidence reader.** New `PART_READERS`: a part is inherited only by an item whose type reads it (group-by → aggregate; function/as → aggregate, derive; normalizers → normalize), or by an untyped item without an operator (`implied_type` then decides). GB's layouts still merge. |
| REV3-2 | **P1 silent-wrong** CONFIRMED | `_device_map.settle_iterate` (GC) | `iterate_period` reads the label and the rows together. So "Từng kho tháng trước" over `[Kho A, Kho B]` read as the period "tháng trước", and the **2-item map was dropped**: one device step ran, with no items. | **Fixed:** an iterate becomes the run period only when it has fewer than 2 distinct items (`_item_set`). A list of 2 or more items is a fan-out whatever its label says. The label's period still sets the map's date defaults (`ds_period`). |
| REV3-3 | **P1 boundary / silent drop** CONFIRMED | `team_compose` `rule_questions` ↔ `services/ui-v2` | `team_proposal.rule_questions` had no consumer anywhere (Portal, Cowork, chat). It carries the held rule steps (`rule_not_executable`, gate/consensus holds), plus `sample_not_source`, `write_target`, `map_items` and GA's notes. A step the composer held back vanished from the draft without the question that explains it ever reaching the person (R-9 "Tím hỏi lại"). The delta routes more items there (F2/GB asks, GA notes), which made it worse. | **Fixed (FE consumer).** `teachApi.TeachRuleQuestion` + `team_proposal.rule_questions`. `teachDraftModel.draftUnderstanding`: questions (`blocking` not false) join `openQuestions`, the "Còn thiếu thông tin" box, deduped with `clarification_needed`. Notes (`blocking:false`) appear in a new "Ghi chú của hệ thống" list in `TeachDraftPanel`. User guides VN + EN updated. Server shape unchanged: OpenAPI passthrough, traced propose → persisted `team_proposal` → `GET /teach/{sid}` (`get_draft` passes it through). |
| REV3-4 | P2 silent drop | `_compose_sources.drop_write_targets` (GC) | A source judged a write target was removed from `data_sources` with no count and no card. It rests on negative evidence: no fetch op declares the read. | **Fixed:** the removed names are recorded in `grounding.write_targets`, and `write_target_cards()` adds a `blocking:false` card per name to `rule_questions` (`kind: write_target`, `reason: write_target_not_source`). |
| REV3-5 | P2 budget | `_device_map.py` 500/500 | No headroom left (GC debt). | **Fixed, behaviour-neutral:** the param proposals (`_checked`, `_side`, `_proposal`, `_period_range`, `param_proposals`, `_text`, `_key` and the range constants) moved verbatim to NEW `_device_params.py` (146). `_device_map` imports them and re-exports `param_proposals`. It is now 370 LOC. |
| REV3-6 | P2 eval fairness | `eval/teach_compose_extract._clarify_source` | Since AD-GI-1, any `rule_questions` entry counted as "a question surfaced", notes included. A `blocking:false` note could pass a golden clarification check. | **Fixed:** `_asks()` strips `blocking:false` cards before the scan. |
| REV3-7 | P2 | `activate_flow` / `teachDraftModel.activationReadiness` | Activation is not gated on open **blocking** `rule_questions`. After REV3-3 the person sees why a step is missing, but can still activate the team without it. | Ledger: refuse activation (server + readiness) while blocking rule questions are open, or require an explicit "bỏ bước này" confirmation. |
| REV3-8 | P2 | `_device_map.settle_iterate` (GC, AD-GC1) | A 1-item iterate whose label names a period is read as the period, and its single item value is dropped (e.g. "kho A tháng trước", item `Kho A`). There is no structural way to tell a placeholder from a real value. | Ledger: keep the value as a fixed param plus a `blocking:false` card, or ask. |
| REV3-9 | P3 | `_compose_sources.drop_write_targets` | `"" in sites`: one write with no address makes every unread, unaddressed device source a target. Visible now (REV3-4). | Ledger: drop only on an address match, or when both sides are unaddressed and there is exactly one device input. |
| REV3-10 | P3 | `_op_grounding.py` 500/500 | The step-2b helpers cannot be split trivially: `_Known`, `question_for`, `_numbers` and `_release` would create a circular import. | Ledger (as GI): move step 2b plus its dependencies into `_op_question_gate.py`. |
| REV3-11 | P3 | `apps/cowork` | Cowork shows neither `clarification_needed` nor `rule_questions` (R-1 parity; pre-existing). | Ledger. |

**Checked with nothing to report:**
* **§3:** no keyword or name lists. The delta reads structure only:
  * `file_tokens` is a file-name shape;
  * `implied_type` uses the executor's own `_AGG_FUNCS`;
  * `names_missing_part` compares against the op's own vocabulary;
  * `_list_key` and `declared_reads` use data and the one stream resolver;
  * the coercion is schema-driven, JSON literals only.
* **No production names** containing tax, hoadon or reconciliation.
* **Governance:**
  * the approval before a write is untouched (`drop_write_targets` removes a source, never a gate);
  * notify extras still need L3 approval plus domain policy at send (`notify_send` unchanged apart from the tenant stamp);
  * an unevidenced notify is asked, or counted as `data_only`;
  * consensus splits are held structurally (`question_by: consensus`).
* **Tenancy after the ci merge:**
  * `workflow_schedules`: route `tenant_of(p)`; activation goes through `inherited_tenant_sql`;
  * `run_stream_events`, `run_summary` and `notify_sends._claim` go through `inherited_tenant_sql('runs','run_id')`;
  * no other teach writer touches the 7 constrained tables (grep of the branch diff).
* **Boundaries:** `compile_rule` (kind, params) ↔ `team_compose` and `_compose_sources`. `_op_columns` aggregate and derive headers match `operations/aggregate.py` and `derive_column.py`. `rule_notes` card shape ↔ the FE (REV3-3).

### 2. Tests (real numbers, this pass)
* **NEW** `services/tests/test_teach_rec_rev3.py`: **6 passed**. Red-when-reverted, each fix reverted alone and then restored:
  * inheritance → 2 red;
  * period count → 1 red;
  * `write_target_cards` wiring → 1 red;
  * `grounding.write_targets` record → 1 red;
  * scorer `_asks` → 1 red.
* **PG regression**, fresh private template, `-n 0`: 94 files plus `test_guard_surfaces.py`. That is every `test_teach_rec*` plus every test importing `_rule_*`, `_device_map`, `_compose_sources`, `team_compose`, `_op_grounding`, `_analysis_consensus`, `_sample_sources`, `_column_ownership` or `team_composer`. Result: **1205 passed, 0 failed**. Separately, the teach_compose golden scorer tests and rev3: **27 passed**.
* **ui-v2:**
  * `npm run check:fe` exit 0;
  * vitest **1208 passed (138 files)**, +1 test in `teachDraftModel.test.ts`;
  * FE mutation (`proposalQuestions` removed) is covered by the new test.
* **Lint and scans:**
  * `ruff` clean on every changed `.py`;
  * `lint-guardrails --staged` through a temporary index: **ALL CLEAN, 0 BLOCK**, sizes in budget;
  * whole-repo guardrails: 0 BLOCK (the earlier `heldout.json` BLOCK is gone);
  * `secret-scan --staged`: BLOCK 0, WARN 0.
* **Contracts:** not touched. `TeachTeamProposal` is `additionalProperties: true`, and `teachApi.ts` is hand-written.

### 3. Files changed in this pass (uncommitted)
* Runtime: `services/runtime/ai/{_rule_evidence,_device_map,_compose_sources,team_compose}.py`, NEW `_device_params.py`, `ai/eval/teach_compose_extract.py`.
* Portal: `services/ui-v2/src/{lib/teachApi.ts,components/teach/{teachDraftModel.ts,teachDraftModel.test.ts,TeachDraftPanel.tsx}}`.
* Docs: `docs/guide/{user-guide,agentops-user-guide}.html`.
* Tests: NEW `services/tests/test_teach_rec_rev3.py`.

**Autonomous decisions:**
* **AD-REV3-1:** inheritance follows `PART_READERS`.
* **AD-REV3-2:** an iterate with 2 or more items is never a period.
* **AD-REV3-3:** composer cards without `blocking: false` are questions; with it they are notes. Both are shown in the draft panel.

**Effect on R-2:** REV3-1, REV3-2 and REV3-6 can change golden numbers. REV3-6 can only lower a clarification pass that rested on a note. The live golden must be re-measured.

### 4. Scope ✅/❌ (Pass 3)
| R | Status | Note |
|---|---|---|
| R-1 | ✅ | Cowork question parity is REV3-11 (P3). |
| R-2 | ❌ | MEAS4 strict golden **0.70**, held-out **0.64**, both < 0.9. The dominant remaining group is `clean` not composed (11 cases). Re-measure after this pass. |
| R-3 | ✅ | |
| R-4 | ✅ | |
| R-5 | ✅ | `_device_params` split, no behaviour change. |
| R-6 | ✅ (unit) | Real host E2E is still the simulated host (TD-0973). |
| R-7 | ✅ | REV3-2 fixed. REV3-8 is open (P2). |
| R-8 | ✅ | |
| R-9 | ✅ | Held rule steps and notes now reach the person (REV3-3). The activation gate on open questions is REV3-7 (P2). |
| R-10 | ✅ | |
| R-11 | ✅ | |
| R-12 | ✅ with gap | MAP-17, REV2-3 (ledger). |
| R-13 | ✅ | |
| R-14 | ✅ | |
| R-15 | ✅ | |
| R-16 | ✅ | MEAS4 lanes 6/6 PASS. |
| R-17 | ✅ | |
| R-18 | ✅ | |
| R-19 | ❌ | Pending B (T-15). |
| R-20 | ✅ with gap | MAP-8 / TD-0907. |

### 5. Verdict — Pass 3
**Code review: 0 P0, 0 P1 open.**
* Fixed in this pass, each with a RED-when-reverted test: 3 new P1 (REV3-1, REV3-2, REV3-3) and 3 P2 (REV3-4, REV3-5, REV3-6).
* Ledger (orchestrator writes it): REV3-7 and REV3-8 (P2); REV3-9, REV3-10 and REV3-11 (P3).

**NOT READY TO SHIP (CHƯA SẴN SÀNG) on scope:**
* R-2: golden 0.70 / held-out 0.64 < 0.9, and the live re-measure after Pass 3 is pending.
* R-19: pending B.
