# tax-reconciliation-onboarding — Stage 1b (T-2: device step) — handoff

> Spec `docs/specs/tax-reconciliation-onboarding.html` · T-2 · R-5, R-7, BE part of R-4.
> Agent B (vùng B). No commit, no deploy.

## 0. Before coding (rules §13.1)

### What marks "runs on device"
**No new skill type.** A `fetch` op inside the existing **fetch** skill type with
`params.source == "recording"` and **`params.access_method == "device_recording"`** — a
second recording mode next to the server-side `browser_recording` mode. Justification:

* the registry stays at 14 skill types (`test_skill_types_registry.py`);
* a device step *is* a recording fetch: same op kind, same `skill_recordings` row, same
  `recording_id` + `dynamic_params` config (`FETCH_RECORDED_CONFIG_SCHEMA`), same
  pending-sentinel (`rec_pending_*`) → real-id resolution at activate, same proposal
  binding pipeline (`bind_recordings_into_proposal`). Only *where the browser runs*
  differs, which is exactly what `access_method` already encodes;
* downstream ops (transform/merge/reconcile) keep reading the fetch op's frame through
  `fetch_data[op_id]` — the slot `recording_fetch` fills — so nothing downstream learns
  the file came from a laptop.

`browser_recording`-only predicates (`spec_inputs._is_recording_fetch_op`,
session preflight / `derive_required_sessions`) deliberately do **not** match the device
mode: a device step needs no server-side login session (BYOT — the login stays on the
person's machine).

### Files to edit (exhaustive — conflict list)
| File | New? | Why |
|---|---|---|
| `services/runtime/skill_types/_schemas.py` | | `access_method` enum += `device_recording` |
| `services/runtime/specs/fetch_sources.py` | | re-picking source "recording" keeps device mode (+ `filename`) |
| `services/runtime/ai/device_step.py` | new | predicate + compile a device op ⇒ `edge_dispatch` step |
| `services/runtime/ai/spec_workflow.py` | | call the compiler; pending-id resolution also for device ops |
| `services/runtime/devices/replay_payload.py` | new | load steps from `skill_recordings`, resolve params, origin |
| `services/runtime/activities/edge_dispatch.py` | | `replay_web` payload built from the recording; `recording_missing` |
| `services/runtime/activities/device_download.py` | new | step `object_key` ⇒ `load_download_frame` ⇒ `fetch_data[op_id]` |
| `services/runtime/activities/recording_fetch.py` | | recording-family resolver also resolves device ops |
| `services/runtime/devices/step_recordings.py` | new | (teach session, step) ↔ recording binding store |
| `services/runtime/migrations/teach_step_recordings.py` | new | idempotent table |
| `services/runtime/migrations/__init__.py` | | registry wiring (one import + one call) |
| `services/api/routes_device_recordings.py` | | `teach_session_id`/`step_key`, list, attach |
| `services/api/_provisional_recording_binding.py` | | step-keyed binding before the legacy heuristic |
| `services/tests/_de_support.py` | | seed the recording the existing `replay_web` tests reference |
| `services/tests/test_edge_dispatch_device_step.py` | new | compile + dispatch + `recording_missing` |
| `services/tests/test_edge_dispatch_download_table.py` | new | object_key ⇒ table, merge+reconcile, corrupt ⇒ fail |
| `services/tests/test_device_recordings_teach_binding.py` | new | POST/list/attach + proposal binding |

### Templates followed
* compile: `activity_graph.compile_activity_step` (activity step shape) and the
  `_fetch_receipt` wiring in `spec_workflow._wire_inputs` (`_`-prefixed engine input).
* table fill: `recording_fetch.resolve_browser_recording_fetch_data` (same `fetch_data`
  slot, same `resolve_download_data`/`load_download_frame` reader, fail-closed).
* params: `recording_fetch._resolved_recording_params` (`recording_params.resolve_param_config`)
  and `replay_engine._substitute` (the one `{{runtime.X}}` substitution).
* migration: `migrations/edge_pairing_display.py` (own module, idempotent, one-line wiring).
* route: the existing `POST /devices/recordings` (same permission, tenant from token, audit).

## 1. Files changed

| File | Δ | What |
|---|---|---|
| `services/runtime/skill_types/_schemas.py` | M | `FETCH_RECORDED_CONFIG_SCHEMA.access_method` enum += `device_recording`; `filename` (string 1–200) |
| `services/runtime/specs/fetch_sources.py` | M | `DEVICE_ACCESS_METHOD`, `RECORDING_ACCESS_METHODS`; canonical "recording" keeps `device_recording` + `filename`; recording config accepts `access_method`, `filename` |
| `services/runtime/ai/device_step.py` | new | `is_device_recording_fetch_op`, `device_fetch_ops`, `compile_device_step` (+ constants) |
| `services/runtime/ai/spec_workflow.py` | M | `_attach_device_step` called in the `ai_generated` branch; pending-id resolution also for device ops |
| `services/runtime/devices/replay_payload.py` | new | `replay_web_material` (load steps, resolve params, `{{runtime.X}}` substitution, origin), `ReplayPayloadError`, `refusal` |
| `services/runtime/activities/edge_dispatch.py` | M | `replay_web` payload built from the recording; refusal = audit `edge.job.refused` + non-retryable `EdgeRecordingUnusable` (489 LOC) |
| `services/runtime/activities/device_download.py` | new | `resolve_device_recording_fetch_data`, `load_device_table`, `sniff_suffix` |
| `services/runtime/activities/recording_fetch.py` | M | recording-family resolver first resolves device ops (one call) |
| `services/runtime/devices/step_recordings.py` | new | binding store: `bind`, `list_for_session`, `bindings_for_session`, `require_session`, `recording_in_tenant` |
| `services/runtime/migrations/teach_step_recordings.py` | new | table DDL (idempotent) |
| `services/runtime/migrations/_steps_platform.py` | M | `_apply_device_layer_postgres` = edge_pairing_display → teach_step_recordings |
| `services/runtime/migrations/__init__.py` | M | wiring swapped to the device-layer wrapper (net 0 lines; file stays 499 ≤ 500 — `test_registry_sources_within_loc_budget`) |
| `services/api/routes_device_recordings.py` | M | body `teach_session_id`/`step_key`; `GET /devices/recordings/sessions/{id}`; `POST /devices/recordings/{id}/attach` (343 LOC) |
| `services/api/_provisional_recording_binding.py` | M | `bind_teach_step_recordings` runs before the heuristic; heuristic skips step-bound rows/cards |
| `services/tests/_de_support.py` | M | `seed_recording`, `DEMO_RECORDING_ID`, `DEMO_STEPS`; `seed_run` seeds `rec_demo` (the existing `replay_web` fixtures now need a real recording) |
| `services/tests/test_edge_dispatch_device_step.py` | new | 11 tests |
| `services/tests/test_edge_dispatch_download_table.py` | new | 11 tests |
| `services/tests/test_device_recordings_teach_binding.py` | new | 14 tests |

No change to `apps/**`, `services/ui-v2/**`, `contracts/**` (extension/app contract unchanged).

## 2. Contracts (field by field)

### 2.1 `POST /devices/recordings` (permission `recording.manage`, 201)
Request (`extra="forbid"`):

| Field | Type | Rule |
|---|---|---|
| `steps` | `object[]` 1..1000 | `RECORDED_STEPS_ARRAY_SCHEMA`, else 422 |
| `skill_id` | `string?` 1..128 | owner A |
| `source_key` + `team_session_id` | `string?` 1..128 | owner B (legacy provisional pair — still accepted) |
| **`teach_session_id`** | `string?` 1..128 | **new** — Dạy việc session (`team_sessions.id`, caller's tenant, else **404**) |
| **`step_key`** | `string?` 1..128 | **new** — step key in that session's draft |
| `name` | `string?` ≤200 | |
| `target_url` | `string?` ≤2048 | becomes the replay `origin` |

Rules: `teach_session_id` and `step_key` both or neither (400); `teach_session_id` + `team_session_id` together → 400. With the pair and no `skill_id` the row is provisional with `team_session_id = teach_session_id`, `source_key = source_key ?? step_key` (so re-recording a step versions up), and `teach_step_recordings(session, step_key) → recording_id, recorded_here=true` is upserted. With `skill_id` + pair: owned by the skill and bound to the step.

Response: `{recording_id, skill_id, source_key, team_session_id, teach_session_id, step_key, version, status:"draft", step_count, session_phase_end}` (`teach_session_id`/`step_key` null when not sent). Audit `device.recording.saved` payload gains `teach_session_id`, `step_key`.

### 2.2 `GET /devices/recordings/sessions/{teach_session_id}` (new, `recording.manage`)
Path not query: `GET /devices/recordings` would be shadowed by `GET /devices/{device_id}` (registered first in `routes_devices`). 404 when the session is not the caller's tenant's.
```json
{"teach_session_id": "…", "steps": [
  {"step_key": "tai_mst_1", "recording_id": "rec_…", "recorded_here": true,
   "name": "…", "version": 1, "status": "draft", "target_url": "https://…",
   "step_count": 3, "recorded_at": "ISO-8601", "bound_at": "ISO-8601"}]}
```
Ordered by `step_key`. `step_count` = recorded steps incl. the `__login_phase_end` marker ("Đã ghi: N bước"). Distinct `recording_id`s = recordings offered for reuse.

### 2.3 `POST /devices/recordings/{recording_id}/attach` (new, `recording.manage`, 200)
Body `{teach_session_id, step_key}` (both required, `extra="forbid"`). Replaces the step's binding. 404 for a session or recording outside the caller's tenant. Response `{teach_session_id, step_key, recording_id, recorded_here:false}`; audit `device.recording.attached`.

### 2.4 Device step in the skill spec (marker = op `access_method`)
```json
{"id": "thue_1", "kind": "fetch", "params": {
  "source": "recording", "access_method": "device_recording",
  "recording_id": "rec_… | rec_pending_<skill>",
  "dynamic_params": {"mst": "0101234567"},
  "filename": "thue-1.xlsx", "sheet": "…", "sheet_pattern": "…"}}
```
`dynamic_params` values must be strings (build fails otherwise); `filename`, `sheet*` optional. At most ONE device op per skill (build fails otherwise). Proposal card step key = `config_draft.step_key`, else card `id`.

### 2.5 In the workflow definition (`build_workflow_definition`)
For node `<nid>` with a device op, two steps (machine step first, topo order):
```json
{"id": "<nid>__device", "type": "activity", "activity": "edge_dispatch",
 "title": "<label> — chạy trên máy",
 "inputs": {"kind": "replay_web", "recording_id": "rec_…", "step_id": "<nid>__device",
            "dynamic_params": {"mst": "…"}, "filename": "thue-1.xlsx"},
 "retry_policy": {"max_attempts": 0, "initial_interval_s": 60, "max_interval_s": 900},
 "device_for": {"step_id": "<nid>", "op_id": "thue_1"},
 "depends_on": ["<the node's upstream deps>"]}
{"id": "<nid>", "type": "ai_generated", "config": {"skill_spec": …},
 "inputs": {…, "_device_object_key": "${<nid>__device.object_key}"},
 "depends_on": [… , "<nid>__device"]}
```
`step_id` is explicit because the generic activity path pops `_task_id`. No `steps` in the definition (R-5). A `rec_pending_*` id compiles; the run fails that step with `recording_missing`. Activate-time pending→real resolution now also rewrites device ops. A graph node already named `<nid>__device` → `ValueError` (GRAPH_INVALID).

### 2.6 Job payload (`edge_jobs.payload`, server → gateway → app → extension; contract unchanged)
`{kind:"replay_web", level:2, recording_id, steps, dynamic_params, origin, filename?, upload:{…presigned PUT…}}`
* `steps` — `skill_recordings.recorded_steps` (tenant-scoped) with `{{runtime.X}}` in `value`/`url` substituted via `replay_engine._substitute`; `${X}` left for the extension. **Server-owned:** `steps`/`dynamic_params`/`origin` written in the definition are overwritten.
* `dynamic_params` — the step's fixed params (always) + the recording's `dynamic_param_config` (fixed/relative/runtime via `recording_params.resolve_param_config`) + run-input scalars **only for keys the recording references**.
* `origin` — `scheme://host[:port]` of `target_url`, else of the first step URL (the host enforcer needs it for the allowlist).
* Refusals (no job is queued, audit `edge.job.refused {step_id, reason, recording_id}`, `ApplicationError(type="EdgeRecordingUnusable", non_retryable=True, details=(reason,))`, message `"<reason>: …"`):
  `recording_missing` (absent / other tenant / `archived` / no steps) · `recording_needs_rerecord` · `param_missing` (a referenced key has no value) · `param_invalid` (non-string params, `{{credentials.*}}`) · `recording_invalid` (no origin derivable).

### 2.7 Output → table binding
`run_skill_spec` → `recording_fetch.resolve_browser_recording_fetch_data` → `device_download.resolve_device_recording_fetch_data`: for the device op, `inputs._device_object_key` → `load_device_table` → `specs.artifact_data.load_download_frame` (`csv_io.read_csv_robust` / `read_excel_robust`) → `fetch_data[op_id]` — the slot `recording_fetch` fills; the interpreter's `fetch` op returns it to the skill's ops. Key without an informative suffix (no `filename`) → type sniffed from the first 4 KiB via the shared S3 gateway (`PK..` xlsx/zip, `D0CF11E0` xls, text → csv). Fail-closed `OperationError(kind="fetch")` at that skill step: HTML/XML (portal error/login page), PDF, binary, 0 bytes, corrupt workbook, **0 data rows**, wired key empty. Not wired (trial/dev) → op left to `FetchNotAvailable` (honest "simulated").

## 3. Migration
`teach_step_recordings(tenant_id, teach_session_id, step_key, recording_id → skill_recordings(id) ON DELETE CASCADE, recorded_here BOOL, bound_by, bound_at, PK(tenant_id, teach_session_id, step_key))` + index `(tenant_id, recording_id)`. `CREATE … IF NOT EXISTS`; applied via `_steps_platform._apply_device_layer_postgres` from `_apply_all`. Real-PG idempotency covered by `test_migration_registry_split.py` (fresh migrate twice, schema byte-identical) — 16 passed.

## 4. Tests (real output, `-n 0`, own port-forward `127.0.0.1:5446` → `kind-agentos`)
```
test_device_recordings_teach_binding.py: 14 passed, 1 warning in 5.61s
test_edge_dispatch_device_step.py: 11 passed in 4.76s
test_edge_dispatch_download_table.py: 11 passed in 2.21s
test_de_dispatch_byot.py: 17 passed · test_de_channel_seq.py: 18 passed · test_de_recordings.py: 15 passed
test_de_schedule_and_pack.py: 10 passed · test_edge_job_level.py: 12 passed · test_de_devices_api.py: 25 passed
test_provisional_recording_binding.py: 7 passed · test_recording_binding_propagation.py: 12 passed
test_recording_fetch.py: 29 passed · test_recording_fetch_run_form.py: 18 passed · test_fetch_sources.py: 9 passed
test_migration_registry_split.py: 16 passed · test_activate_flow.py: 32 passed · test_d4_workflow_scoped_bindings.py: 24 passed
test_spec_workflow.py: 1 failed, 29 passed · test_rc6_recording_bind_trial.py: 1 failed, 1 passed
```
26 files: **432 passed, 2 failed — both pre-existing**, same failing test on a clean `HEAD` worktree:
`test_spec_workflow.py::TestCrossStepWiring::test_divergent_input_wired_to_sole_dependency_output`,
`test_rc6_recording_bind_trial.py::…::test_mode_b_trial_replays_taught_recording`
(also pre-existing on HEAD: `test_skill_types_registry.py` 17 ≠ 14 ×2).

Red-when-reverted, run for real: revert `_attach_device_step` → 1 failed; revert the `replay_web_material` block → 6 failed; revert `bind_teach_step_recordings` → 2 failed; revert the device resolver hook → 8 failed.

## 5. Open issues
1. **Port 5433 is v2.** The forward on 5433 is `kind-ho-agentops` (v2 Postgres — auth fails, and it must not be used). The agentos forward (5445, and mine on 5446) drops under bursts; `-n 4` also hits a pre-existing env error at the first `services.api.app` import per xdist worker (`must be owner of table intent_example`, proven on a clean baseline). Run these suites with `-n 0`.
2. **Baseline proof touched the other agent's files.** I ran `git stash push -u -- services/` once for ~35 s, which also stashed vùng A's uncommitted files; `stash pop` restored everything (no conflicts, stash empty, all files present). Later baselines used a `HEAD` worktree instead.
3. **Cowork (stage 2, vùng D)** must send `teach_session_id` + `step_key` instead of the capture id as `team_session_id`; the legacy pair still saves (no binding).
4. **Teach UI (stage 2, vùng C)** must put `config_draft.step_key` (or rely on card `id`) and the `device_recording` op shape (§2.4); `operation_synthesizer` still forces `browser_recording` for portal sources — the analysis must choose `device_recording` (not touched here).
5. **R-7 lists xml** — `load_download_frame` has no xml reader; an XML/HTML download fails loud ("không phải bảng dữ liệu"). A generic xml reader is an Open Question for B.
6. **Login notice (R-6)**: the step's fixed params (`mst`) always travel in `dynamic_params`, so the host can say "Đăng nhập … cho MST …"; the wording is vùng D.
7. Pending `rec_pending_*` device ops compile and fail at run (`recording_missing`); activate is not blocked. If an activate-time gate is wanted, add it to the contract validator (not done here).
8. Pre-existing, unrelated: `spec_workflow.py:889` ruff F401 (`_BUILD_HARD_CONTRACT_CODES` unused) — not touched. Spec §Tasks / tracker / TECHDEBT not edited (orchestrator owns the spec); suggested ledger rows: items 1, 5, 8.

## Orchestrator fixes after the stage (2026-10-20)

- **`team_sessions` single owner.** Stage 1b added a raw `team_sessions` query in `runtime/devices/step_recordings.py::session_exists`, which turned `test_teams_session_store_dsn_guard` red.
  - The session check now goes through `teams_session_store.get_teams_session_store().get_scoped()` in `routes_device_recordings._require_session`; `session_exists` / `require_session` are removed from `step_recordings`.
  - The test fixture points the session store at the `pg_store` clone (`AGENTOS_DB_URL` + `reset_store()`), following the pattern in `test_pagination_routes.py`.
  - Re-run: `-k "dsn_guard or teach_binding or device_recordings or de_recordings or provisional_recording or edge_dispatch or chat_worker"` → 124 passed, 2 skipped.
- **`params.filename`.** This stays an optional hint (`device_step.py:129`, `device_download.py:148`). The fetch op schema has no such field, so stage 2c does not emit it, and the file type is taken from the downloaded key's suffix. No schema change is made in this spec.
