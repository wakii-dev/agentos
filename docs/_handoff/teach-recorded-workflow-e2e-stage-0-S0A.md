# teach-recorded-workflow-e2e — Stage 0 · S0-A (T-1: contracts + ADRs)

Owner: KhoiPD@fpt.com · 2026-10-21 · branch `feat/v3-teach-recorded-workflow` (uncommitted; `contracts/**` is **staged** with `git add`, because `make contracts-check` compares the worktree against the index — nothing is committed)

## Files changed

| File | Change |
|---|---|
| `contracts/openapi/agentos-core.yaml` | +12 operations (below), 2 tags (`teach`, `recordings`), 3 path parameters (`TeachSessionId`, `RecordingId`, `StepId`), 1 response (`CodedUnprocessable`), ~45 schemas; `EdgeJobView` gains optional `profile`, `test_replay_id`, `probe_id` |
| `contracts/schemas/edge-job.schema.json` | `EdgeJobKind` ⊕ `replay_test`, `session_probe`, `open_login`; optional top-level `profile` (`$defs/EdgeJobProfile`), `test_replay_id` (`^etr_`), `probe_id` (`^dsp_`); `run_id` semantics documented for run-less jobs. Backward compatible: every new field is optional. |
| `contracts/schemas/recording-param-schema.schema.json` | **new** — `RecordingParamSchema` (D-5), `$defs` prefixed `RecordingParam*` |
| `contracts/generated/{ts,python,rust}/**` | regenerated (`make contracts-gen`) |
| `docs/adr/adr-map-step-fan-out.html` | **new** — ADR-0090 (map = Orchestration DSL construct, R-7/R-20, reverses tax OQ-2) |
| `docs/adr/adr-recording-step-list-not-opchain-surface.html` | **new** — ADR-0091 (D-4) |
| `docs/roadmap/decisions/0090-map-step-fan-out.md`, `0091-recording-step-list-not-opchain.md` | **new** — md ADRs in the 0073 format that point at the HTML ADRs |

The generator config needed no change: `scripts/contracts/bundle.mjs` picks up every `contracts/schemas/*.schema.json` (the title must equal the PascalCase filename, and `$defs` keys must be prefixed; both are respected). The toolchain was installed in this worktree with `bash scripts/contracts/install.sh` (gitignored `scripts/contracts/{node_modules,.venv}`).

## Routes — implement against these (all WITHOUT `/api`, bearer auth, `{detail}` error envelope)

Error codes: `TeachRecordedErrorCode` = `param_invalid · param_missing · recording_invalid · profile_missing · profile_unavailable · account_mismatch · login_timeout · parts_missing · draft_version_stale`. They travel inside the existing `{detail}` envelope, so no ADR is needed:
- a `422` from `CodedUnprocessable` has a `detail` list of `CodedFieldError {loc, msg, type: <code>, key?, reason?}`. `reason` is one of `type|enum|min|max|format|relative|required|duplicate|bind|check`;
- a `409` uses `detail: "<code>"`;
- job, test-replay and map outcomes use the plain string.

| # | Route · operationId | Request | 2xx response | Notes / errors |
|---|---|---|---|---|
| 1 | `GET /teach` · `list_teach_sessions` (**exists**: `routes_teams_drafts.list_drafts`) | query `page`, `page_size`, **`mine` ∈ {0,1}** (new) | `TeachSessionPage {ok, data: TeachSessionSummary[], page, page_size, total}`. Summary = `{session_id, name, phase, status, skill_count, updated_at}` (unchanged) | `mine=1` ⇒ owner filter even for admin. **T-6 must add the `mine` param to the handler.** The contract only pins `/devices` and `/workflows` query params today, so nothing reds yet. |
| 2 | `GET /teach/{session_id}` · `get_teach_session` (**exists**: `get_draft`) | — | `TeachSessionEnvelope {ok, data: TeachSessionDetail}`. Detail is `additionalProperties: true` and **requires new** `draft_version` (int ≥ 0) + `last_event_seq` (int ≥ 0, 0 = none) | 404 not owner (admin may read). |
| 3 | `PATCH /teach/{session_id}` · `patch_teach_session` (**exists**: `patch_draft_meta`) | `TeachSessionPatch {name?, phase?, form_draft?, domain?, draft_version?}` | `TeachSessionPatched {ok, data: {session_id, draft_version (new), …changed}}` | **409 `detail:"draft_version_stale"`** when the sent version ≠ current. `draft_version` omitted ⇒ accepted unchecked (legacy, last write wins). Every draft-mutating route (`/chat`, directive, spec, recording-binding, this one) increments `draft_version` and appends a `draft_patch` event. |
| 4 | `GET /teach/{session_id}/events` · `stream_teach_session_events` (**new**, T-6) | header `Last-Event-ID` (int seq) | `text/event-stream`: `id: <seq>` / `event: <kind>` / `data: TeachSessionEvent` + `: ping` | `TeachSessionEvent {seq ≥1, kind, at, door: portal\|cowork\|server\|null, payload}`. `kind` ∈ `chat_turn \| draft_patch \| recording.saved \| test_replay.started \| test_replay.done`. Payloads are below. 404 not owner. |
| 5 | `GET /recordings/{recording_id}/params` · `get_recording_params` (**new**, T-2) | — | `RecordingParamsView {recording_id, skill_id?, version, param_schema_hash (sha256 hex of canonical JSON), param_schema: RecordingParamSchema, updated_at?}` | `recording.manage`, or the owner of the teach session for a temporary recording. A v1 config is returned already upgraded to v2 (nothing is written). |
| 6 | `PUT /recordings/{recording_id}/params` · `put_recording_params` (T-2) | `RecordingParamSchema` | `RecordingParamsView` | 422 `CodedUnprocessable` (`param_invalid` with key+reason; `recording_invalid` for a bind/check to a missing seq). Writes `dynamic_param_config` of this version (no new version). Audit `recording.params.updated`. |
| 7 | `POST /devices/test-replays` · `create_device_test_replay` (T-4) | `DeviceTestReplayCreate {teach_session_id, step_key, recording_id, device_id?, sample?: {key: str\|num\|bool}, param_set_row_key?}` | **202** `DeviceTestReplay` (`verdict: pending`) | 404 session not own; 409 device revoked or missing `replay_web` capability; 422 coded (`param_invalid`/`param_missing`/`recording_invalid`). Never a run. A write step stops before its submit point. Audit `edge.test_replay.run`. |
| 8 | `GET /devices/test-replays/{test_replay_id}` · `get_device_test_replay` (T-4) | path `^etr_[0-9a-f]{8,32}$` | `DeviceTestReplay` | `stale` is computed on read (the recording version or `param_schema_hash` moved). |
| 9 | `POST /devices/probes` · `create_device_session_probes` (T-4) | `DeviceSessionProbeCreate {workflow_id, step_id?}` | **202** `DeviceSessionProbeList {items: DeviceSessionProbe[]}` | `devices.link`, machine owner. One probe per distinct (device, origin, profile); offline ⇒ `result: offline` and no job. `login_required`/`offline` are notified via `services/notifications` (de-duplicated). |
| 10 | `POST /devices/probes/{probe_id}/open-login` · `open_device_probe_login` (T-4) | path `^dsp_[0-9a-f]{8,32}$` | **202** `DeviceOpenLoginAck {probe_id, job_id}` | 404 not owner; 409 machine offline. Queues `open_login` (L0) in the probe's profile. |
| 11 | `GET/PUT /workflows/{wf_id}/param-sets/{step_id}` · `get_workflow_param_set` / `put_workflow_param_set` (T-3) | PUT `WorkflowParamSetPut {rows: WorkflowParamSetRow[1..50], login_policy: fresh\|shared = fresh}`; row = `{row_key? (^wpr_…, server-minted, stable), label, values: {key: scalar}}` | `WorkflowParamSet {param_set_id (^wps_), workflow_id, step_id, rows, login_policy, status: active\|archived, updated_by?, updated_at?}` | `workflow.edit`. 404 if the step is not a map step. 422 coded `param_invalid` (`loc=["body","rows",i,"values",key]`). Audit `param_set.updated`. |
| 12 | `GET/PUT /workflows/{wf_id}/notify-recipients` · `list_…` / `put_workflow_notify_recipients` (T-5) | PUT `NotifyRecipientsPut {step_id, emails[] (≤50, pattern ^[^@\s]+@[^@\s]+$)}` = the full EXTRA list | `NotifyRecipientList {workflow_id, items: NotifyRecipient[], requires_activation_approval}`; item = `{step_id, email, role: owner\|extra, status: active\|removed, added_by?, added_at?}` | Owner may add/remove only self; others need `workflow.edit` (403). Audit `notify.recipient.added/removed`. Any extra recipient ⇒ L3 ⇒ approval gate at activation. |
| 13 | `GET /runs/{run_id}/summary` · `get_run_summary` (T-5) | — | `RunSummary {run_id, numbers: {counts: {name: int}, rules?: [{rule_id, label, rows_before, rows_after}]}, narrative? , narrative_status: verified\|held\|none, artifacts?: [{name, object_key}], created_at}` | Same gate as `GET /runs/{run_id}`; 404 while there is no summary yet. |

SSE payloads (`TeachSessionEvent.payload`):
- `TeachChatTurnPayload {turn_id, role: user|assistant, content (redacted), phase?, card?}`
- `TeachDraftPatchPayload {draft_version, changed: [top-level keys]}`: the client reloads, no diff is shipped
- `TeachRecordingSavedPayload {recording_id, version, step_key?}`
- `TeachTestReplayPayload {test_replay_id, step_key, verdict}`

New run-stream frames (D-13, for T-6 `routes_streams.py`, schemas only, no path added): `RunMapItemEvent {step_id, child_step_id?, index, total, row_label?, status: pending|running|ok|failed|awaiting_login|account_mismatch}` · `RunAwaitingLoginEvent {step_id, job_id?, origin, row_label?, profile_mode, profile_key?}` · `RunResultEvent {run_id, narrative_status}`.

`DeviceTestReplay` fields:
- Required:
  - `test_replay_id`
  - `teach_session_id`
  - `step_key`
  - `recording_id`
  - `recording_version`
  - `param_schema_hash`
  - `verdict` (`pending|pass|fail|error`, = DB `edge_test_replays.verdict`)
  - `stale`
  - `created_at`
- Optional:
  - `params`
  - `job_id`
  - `device_id`
  - `fail_reason` (a code above, or `step_failed|login_required|expectation_failed|timeout|device_offline`)
  - `failed_step_seq`
  - `step_results[] {seq, action, status: ok|failed|skipped, error?, screenshot_object_key?}`
  - `file {object_key, filename?, sha256?, bytes?}`
  - `preview {columns[], rows[≤5][]}`
  - `diff`, where `DeviceTestReplayDiff` = `{ok, file_kind?{expected, actual, ok}, required_columns?{missing[], ok}, row_count?{actual, min, max, ok}, account_check?{mismatched_keys[], ok}}`
  - `created_by`
  - `finished_at`

`DeviceSessionProbe`: `{probe_id, device_id, workflow_id?, step_id?, origin, profile_mode, profile_key? (null = default; DB stores ''), row_label?, result: pending|ok|login_required|offline|error, job_id?, firing_at?, notified_at?, created_at, finished_at?}`.

## Edge job contract (T-4 server side, T-7 gateway/host)

- `kind` adds `replay_test` (R-6: read-only, stops before the submit point, never sends), `session_probe` (L0: open the origin in the profile, detect login, close tab, report ok/login_required) and `open_login` (L0: open the sign-in page in the profile).
- `profile: EdgeJobProfile {mode: default|isolated, key: sha256hex|null, label: string|null}`. `key` is required iff isolated, `sha256(tenant, workflow_id, step_id, row_key)`, never an account name. The host refuses a browser job without a valid profile → `profile_missing`, and an isolated profile without the extension → `profile_unavailable`. It never falls back to the default profile.
- **`run_id` on the wire stays a required non-empty string** (no breaking change to the generated Rust/TS). For run-less jobs the DB `edge_jobs.run_id` is NULL (S0-B AD-S0B-2), and the wire carries the correlation id (`test_replay_id` / `probe_id`). `jobs.py::to_wire` must fill it, and consumers must branch on `kind` / `test_replay_id` / `probe_id` (the gateway must not signal Temporal for these).
- `open_login` carries `probe_id` when it comes from a probe, else the parked run's `run_id`. This matches S0-B `chk_edge_jobs_linkage`.

## Exit gate (run 2026-10-21)

- `make contracts-gen && make contracts-check` → `[contracts/check] OK — contracts and generated clients are in sync.` **exit 0**. The gen step also passes `tsc --noEmit`, the pydantic construct check and `rustfmt --check`.
- pytest on PG 5434 (`-n 0`, worker `teach_s0a`): `scripts/ci/tests/test_contract_shapes.py`, `test_edge_job_level`, `test_run_status_contract`, `test_workforce_contract`, `test_de_enrolment`, `test_workflow_owner_assign`, `test_sso_providers`, `test_routes_mcp_servers`, `test_de_gateway_contract`, `test_chat_cards_schema`, `test_skill_spec_schema_sot`, `test_de_job_lifecycle` → **221 passed, 3 failed**:
  - `test_contract_shapes.py::test_workflow_acks_are_closed_and_match_return[WorkflowUpdated…]` was **already red on a clean `HEAD`** (proved in a detached worktree: `update_workflow not found` in the route source), so it is not caused by this change.
  - `test_edge_job_level.py::test_every_contract_kind_has_a_default_level` is **red by design until T-4** adds the 3 kinds to `edge_dispatch.DEFAULT_LEVEL_BY_KIND` (spec: L0 probe/open_login, ≤2 replay_test).
  - `test_de_enrolment.py::test_every_device_path_in_the_contract_is_actually_registered` is **red by design until T-4** registers `/devices/test-replays*` and `/devices/probes*`.
- ui-v2 `src/lib/labels.test.ts` (reads the generated `openapi.ts`): 6/6 pass. BFF `tsc --noEmit`: clean.
- **Rust (compile breaks by design; T-7 must handle them):**
  - `services/edge-gateway` `cargo test --no-run`: `tests/contracts_edge_job.rs` has a deliberately exhaustive `match` on `EdgeJobKind`. It now fails with E0004, and its own comment says the task must deal with this.
  - `apps/cowork/src-tauri` `cargo check --tests`: the **lib does not compile** (E0004 at `src/enforcer.rs:175` and `:483`, exhaustive matches on `EdgeJobKind`).
  - The gateway lib itself compiles.
- `scripts/secret-scan.sh` on every file written: `BLOCK=0 WARN=0 INFO=0 CLEAN`.

## OQ-8 (Chrome: extension inside an isolated profile) — D-18 row "unverified" → **verified (flag) / partially verified (policy)**

- **Verified:**
  - Chromium's PSA "Removing `--load-extension` flag in Chrome branded builds" (chromium-extensions group, April 2025) says branded Google Chrome **from 137** no longer loads extensions via `--load-extension`.
  - The flag still works in Chromium and **Chrome for Testing**.
  - Source: https://groups.google.com/a/chromium.org/g/chromium-extensions/c/1-g8EFx2BBY
- **Partially verified:**
  - `ExtensionInstallForcelist` is a machine-level policy, so it applies to every profile of that browser, including a Cowork-managed `--user-data-dir`.
  - Chromium-family docs say that force-installing an extension **outside the store** needs one of:
    - a Windows machine joined to AD or Azure AD;
    - a macOS machine managed by MDM.
  - A **store-listed** extension can be force-installed on any machine.
  - Sources are Edge's copy of the same Chromium policy and Samsung's copy. Google's own policy page did not render through the fetch tool, so Chrome's exact wording is unconfirmed:
    - https://learn.microsoft.com/en-us/deployedge/microsoft-edge-policies/extensioninstallforcelist
    - https://developer.samsung.com/browser/policy/extension-install-forcelist.html
- **Implication for AD-4 / T-7.** An isolated profile needs one of:
  - (a) IT force-installs the Cowork extension by policy. Off-store, this needs MDM on the Mac or a domain-joined Windows machine; FPT IT must confirm.
  - (b) A one-time manual install per profile.
  - (c) Cowork drives **Chrome for Testing**, which still honours `--load-extension`. This option is not in the spec and is raised here as a question for B, not built.

  Without any of these, the host answers `profile_unavailable`, as already decided. T-7 should detect "extension present in this profile" before running.

## Decisions (autonomous, for spec §D-19)

- AD-S0A-1: named error codes ride inside the existing `{detail}` envelope (`CodedFieldError` items / `detail` string), so there is no new error shape and no ADR (api-contract.md §4).
- AD-S0A-2: the wire `EdgeJob.run_id` stays required. Run-less jobs carry their correlation id there, with explicit `test_replay_id` / `probe_id`. This avoids a breaking `String → Option<String>` change in the generated Rust used by the gateway and host.
- AD-S0A-3: ids are `etr_` (test replay), `dsp_` (probe), `wps_` (param set), `wpr_` (param-set row, server-minted and stable, which is what the isolated profile key hashes).
- AD-S0A-4: the HTTP schema of the parameter schema **mirrors** `recording-param-schema.schema.json` (same pattern as `DeviceWriteFormSummary`). The JSON Schema file is the owner.
- AD-S0A-5: `RecordingParamsView` uses the field `param_schema`, not `schema`, to avoid the pydantic `schema` alias. Relative defaults use the real `relative_date.py` grammar (`M-1:SOM`/`M-1:EOM` = last month). The spec's `PREV_MONTH_START` example is illustrative only.
- AD-S0A-6: `/teach` routes were added to the contract only for what this spec touches (list, get, patch, events). Path param `session_id` matches the code.
- Spec D-4 names `write_commit_point.py`, which does not exist; the real symbol is `services/runtime/devices/write_approvals.py::commit_point`, and the ADRs cite that.

## REQUESTS TO OTHER OWNERS

1. **T-7 (gateway + host):** make the exhaustive matches handle the 3 new kinds: `services/edge-gateway/tests/contracts_edge_job.rs`, and `apps/cowork/src-tauri/src/enforcer.rs:175` and `:483`. The Cowork host lib does not compile until this is done. Also enforce `profile` (`profile_missing` / `profile_unavailable`).
2. **T-4:** register routes 7–10. Add the 3 kinds to `DEFAULT_LEVEL_BY_KIND`, `devices/jobs.py::JOB_KIND_VALUES` and `devices/capabilities.py::_KIND_TO_CAPABILITY` (replay_test/probe/open_login → `replay_web` capability, presumably). `jobs.py::to_wire` must emit `profile`/`test_replay_id`/`probe_id` and put the correlation id into `run_id` when the column is NULL.
3. **T-4 (owner of `migrations/edge_test_replays.py` in Stage 1):** add `param_schema_hash TEXT NOT NULL` to `edge_test_replays`, since evidence is pinned to it for `stale` (spec D-6). Optionally also add `preview JSONB` and file `filename/sha256/bytes`, or compute them on read. `device_session_probes` has no `step_id`/`row_label`/`finished_at` columns; the contract marks them optional, so add them or leave them null.
4. **T-2:** pin `RecordingParamSchema` (HTTP mirror) == `recording-param-schema.schema.json` with a test, as for other mirrors. Add `number`, `datetime` to `FIELD_TYPES`.
5. **T-6:** `GET /teach` `mine` param; `draft_version` + `last_event_seq` on GET; 409 on PATCH; events route; run-stream frames `map_item`, `awaiting_login`, `run_result`.

## Open question (for B, not built)

- D-15 publishes no read route for a probe (`GET /devices/probes/{id}`). Manual-check results reach the person only through notifications. Should a manual "Kiểm phiên ngay" UI need to poll, add the GET route (one line in D-15)?

## Debt (for the orchestrator to ledger)

- P3: `scripts/ci/tests/test_contract_shapes.py::test_workflow_acks_are_closed_and_match_return[WorkflowUpdated]` is red on clean HEAD (`update_workflow` not found in the route source).
- P3: `/teach/*` is mostly undocumented in `agentos-core.yaml`; only the 4 routes this spec touches were added.

## Versions

- openapi-typescript 7.13.0, datamodel-codegen 0.83.0, cargo-typify 0.8.0. These are the repo's pinned toolchain from `scripts/contracts/install.sh` and `package-lock.json`, not upgraded.
- No new library was introduced. Context7 is n/a (OpenAPI 3.1 / JSON Schema 2020-12 as already used).
