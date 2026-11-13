# teach-recorded-workflow-e2e — Stage 1 · S1-D (T-4: R-6, R-10, R-13, R-20 core)

Owner: KhoiPD@fpt.com · 2026-10-21 · branch `feat/v3-teach-recorded-workflow` (uncommitted)

> STATUS: DONE (stage-1 slice). §1–§2 are the FINAL wire shapes for S1-G (host/gateway).

## 1. Job frames (server → device, `EdgeJob`) — for S1-G (gateway + Cowork host)

Common to every kind below:

- `profile: {mode: "default"|"isolated", key: <sha256 hex>|null, label: <row label>|null}` is ALWAYS
  set by the server on `replay_web`, `replay_test`, `session_probe`, `open_login`.
  `mode=default` ⇒ `key=null` (the person's everyday Chrome). `mode=isolated` ⇒ `key` = 64-hex,
  the profile directory name. The server never sends `isolated` without a key (it refuses the step
  with `profile_missing` before queuing). Host: missing/invalid `profile` ⇒ report `degraded`
  `degrade_reason="profile_missing"`; isolated profile without the extension ⇒ `degraded`
  `degrade_reason="profile_unavailable"`. Both are hard denials server-side (never retried).
- Run-less jobs (`replay_test`, `session_probe`, `open_login`): DB `run_id` is NULL; on the wire
  `run_id` carries the correlation id (`test_replay_id` for `replay_test`, `probe_id` for the other
  two). `test_replay_id` / `probe_id` are set as top-level fields. The gateway must NOT signal any
  Temporal workflow for these (branch on `kind` or on `test_replay_id`/`probe_id` being set).
- Capability needed: `replay_web` for all three new kinds.
- `payload.level`: `replay_test` = 2, `session_probe` = 0, `open_login` = 0.

### 1a. `replay_test` (R-6) — "Chạy thử bước này"

```json
{"job_id": "ej_…", "run_id": "etr_…", "step_id": "<step_key>", "kind": "replay_test",
 "test_replay_id": "etr_…", "probe_id": null, "user_scope": "<sub>", "device_id": "dev_…"|null,
 "profile": {"mode": "default", "key": null, "label": null},
 "payload": {
   "kind": "replay_test", "level": 2, "recording_id": "rec_…",
   "steps": [ …recorded steps, placeholders already substituted… ],
   "dynamic_params": {"key": "value"},
   "origin": "https://portal.example",
   "stop_before_seq": 12 | null,
   "account_checks": [{"key": "account_expect", "step_seq": 9, "expected": "0101234567"}],
   "upload":            {<presigned PUT grant>, "object_key": "edge/<tenant>/<etr>/<step_key>/<filename>"},
   "report_upload":     {<presigned PUT grant>, "object_key": "edge/<tenant>/<etr>/<step_key>/replay-report.json"},
   "screenshot_upload": {<presigned PUT grant>, "object_key": "edge/<tenant>/<etr>/<step_key>/failed-step.png"}
 }}
```

- Run the recording exactly like `replay_web` (same steps, same `replayStartIndex`/login rules), in
  the given profile, BUT:
  - `stop_before_seq` set ⇒ the recording is a WRITE (form submit): run only steps with
    `seq < stop_before_seq`, never the submit and nothing after it. A test replay never sends.
  - `account_checks[]`: after the step with `seq == step_seq` has run (or at that point if it is a
    `read_text`), read the visible text of that step's element and compare to `expected`
    (trimmed, exact). Mismatch ⇒ STOP immediately (no download), add the key to `account_mismatch`.
- ALWAYS upload `replay-report.json` (content-type `application/json`) to `report_upload` before
  the terminal frame — success or failure:

```json
{"steps": [{"seq": 0, "action": "navigate", "status": "ok"|"failed"|"skipped",
            "error": null, "screenshot_object_key": null}],
 "failed_step_seq": 7 | null,
 "fail_reason": null | "step_failed" | "login_required" | "account_mismatch" | "profile_missing" | "profile_unavailable" | "timeout",
 "account_mismatch": ["account_expect"],
 "stopped_before_seq": 12 | null}
```

  On a failing step take ONE screenshot, upload it to `screenshot_upload`, and set that step's
  `screenshot_object_key` to `screenshot_upload.object_key` (never another key).
- Terminal frame:
  - downloaded a file ⇒ `succeeded` + `result_ref {object_key: upload.object_key, sha256, bytes}`;
  - write recording stopped at its boundary (no file expected) ⇒ `succeeded`, `result_ref: null`;
  - a step failed / account mismatch ⇒ `failed`, `error` = short text (redacted), report uploaded;
  - sign-in page detected ⇒ `degraded`, `degrade_reason = "login_required"` (tab stays open);
  - profile problems ⇒ `degraded` with `profile_missing` / `profile_unavailable`.

### 1b. `session_probe` (R-13, L0)

```json
{"run_id": "dsp_…", "step_id": "session_probe", "kind": "session_probe", "probe_id": "dsp_…",
 "test_replay_id": null, "device_id": "dev_…",
 "profile": {"mode": "isolated", "key": "<64 hex>", "label": "Đà Nẵng"},
 "payload": {"kind": "session_probe", "level": 0, "origin": "https://portal.example",
             "url": "https://portal.example/report"}}
```

Open `url` in the profile, run `detectLogin`, close the tab. Report `succeeded` (signed in ⇒ `ok`),
`degraded` + `degrade_reason="login_required"` (⇒ `login_required`), `failed` + `error` (⇒ `error`).
No upload, no `result_ref`. The job is pinned to one machine (`device_id` set at queue time).

### 1c. `open_login` (R-8 / R-20c, L0)

```json
{"run_id": "dsp_…", "step_id": "open_login", "kind": "open_login", "probe_id": "dsp_…",
 "profile": {"mode": "default", "key": null, "label": null},
 "payload": {"kind": "open_login", "level": 0, "origin": "https://portal.example",
             "url": "https://portal.example/report", "label": "Đăng nhập cho: Đà Nẵng"}}
```

Open `url` in a focused window of the profile (default ⇒ the person's normal Chrome), show `label`
if any, report `succeeded` as soon as the page is open (do NOT wait for the sign-in). Always raised
from a probe (`probe_id` set) in this stage.

### 1d. `replay_web` (unchanged payload) — now also carries top-level `profile`

From the compiled step (`inputs.profile`, S1-C contract); a step without one ⇒ `{"mode":"default"}`.
Host-reported `degrade_reason` values `account_mismatch`, `profile_missing`, `profile_unavailable`
are hard denials (step fails at once, named), `login_required` keeps the `awaiting_login` wait.

## 2. Server-side result ingest (internal `POST /internal/edge/jobs/{job_id}/report`)

Unchanged body. After `jobs.report` the core settles the linked row in the same transaction:
`replay_test` ⇒ `edge_test_replays` (verdict/diff/preview), `session_probe` ⇒
`device_session_probes.result` (+ notify + auto `open_login` on `login_required`).

## 3. Files changed (all within T-4 ownership; extra claims marked ⊕)

| File | Change |
|---|---|
| `services/runtime/activities/edge_dispatch.py` | split 454→295 LOC: activity + wait loop + `DEFAULT_LEVEL_BY_KIND` (+ `replay_test` 2, `session_probe` 0, `open_login` 0) + `job_level`; profile forwarded; run-less kinds refused here; login-wait hooks |
| `services/runtime/activities/edge_dispatch_kinds.py` (new) | `resolve_run`, `job_payload`, `job_profile` (R-20, `profile_missing` non-retryable), capability check, outcome, `on_awaiting_login` (park once + run event `awaiting_login` + FPT Chat; `login_timeout` past the wait), `on_login_resolved` |
| ⊕ `services/runtime/activities/_edge_outcome.py` | `account_mismatch`, `profile_missing`, `profile_unavailable` = host hard denials (+ hints) |
| `services/runtime/devices/jobs.py` | `JOB_KIND_VALUES` +3, `RUNLESS_KINDS`, degrade constants, `create_runless`, `profile` on `create_or_reuse`, columns/wire +`profile,test_replay_id,probe_id`, `to_wire` puts the correlation id in `run_id` |
| ⊕ `services/runtime/devices/jobs_transitions.py` | `fail_degraded` (login_timeout) |
| ⊕ `services/runtime/devices/capabilities.py` | 3 kinds → `replay_web` capability |
| `services/runtime/devices/replay_payload.py` | typed schema (v2 dict) → `recording_params.validate_params` + `render_values` + `apply_binds` at send time; `ReplayPayloadError.key/detail` |
| `services/runtime/devices/replay_test.py` (new) | create/get test replay (same builder as replay_web), write ⇒ `stop_before_seq = commit_point`, account checks, grants |
| `services/runtime/devices/replay_test_ingest.py` (new, result ingest) | verdict/diff/preview from host report + file; `test_replay.done` teach event; `row_view` (stale) |
| `services/runtime/devices/replay_test_diff.py` (new) | deterministic diff + 5-row preview |
| `services/runtime/devices/session_probe.py` (new) | targets (edge_dispatch steps + S1-C compiled `kind: map` rows), probes, `open_login`, ingest (result ingest), lead/wait constants + tenant override |
| `services/runtime/devices/login_notice.py` (new) | one notice: inbox task (`human_inbox.create_task`) + FPT Chat (`notifications.service.send_text`), de-dup via `notified_at`, audit `device.probe.notified` |
| `services/runtime/devices/runless_results.py` (new, result ingest) | `settle` (same tx as `jobs.report`) + `follow_up` (publish + notices after commit) |
| `services/runtime/devices/profiles.py`, `devices/metrics.py` (new) | `normalise_profile`; `agentos_device_test_replay_total/_seconds`, `agentos_device_session_probe_total` |
| `services/runtime/session_scheduled_gate.py` | device branch: `probe_upcoming_firings` (lead time), `assert_device_sessions_checked` (at firing, never blocks) |
| `services/runtime/ai/trial_runner.py` + `ai/trial_device_evidence.py` (new) | Mode B `teach_session_id` kwarg ⇒ fresh PASS evidence feeds the device fetch op; `result.device_evidence` |
| `services/runtime/migrations/edge_test_replays.py` | + `param_schema_hash TEXT NOT NULL DEFAULT ''`, `failed_step_seq`, `file_meta`, `preview` |
| `services/runtime/migrations/device_session_probes.py` | + `step_id`, `row_label`, `url`, `finished_at` |
| `services/api/routes_device_test_replays.py`, `routes_device_probes.py` (new); `routes_devices.py` (mount); `_devices_internal.py` (report ⇒ settle/follow_up) | routes 7–10 of the contract |
| ⊕ `services/api/devices_gc.py` | sweep `session_probes` (calls `probe_upcoming_firings`) |
| tests (new) | `_teach_rec_device_support.py`, `test_teach_rec_replay.py` (13), `test_teach_rec_replay_dispatch.py` (10), `test_teach_rec_probe.py` (9), `test_teach_rec_trial.py` (5) |
| ⊕ `services/tests/test_devices_gc.py` | fixture stubs the new sweep; expects 6 sweeps |
| ⊕ `services/tests/test_de_channel_seq.py` | host-spelling test also reads `profiles.rs`, `test_replay.rs` |

Not touched: `migrations/_status_vocab.py`, `_steps_platform.py`, `edge_jobs_teach_kinds.py` (S0-B already right), `migrate.py`, `worker.py`.
`test_edge_job_level` and `test_de_enrolment` are green WITHOUT edits (kinds have levels; routes registered).

## 4. Tests (PG 5434, `-n 0`, worker `teach_s1d`)

- New: 37 passed (replay 13 · dispatch 10 · probe 9 · trial 5).
- Migrations: `test_teach_recorded_migrations` + `test_migration_registry_split` + `test_s26a_migrations_pg` → 56 passed (fresh migrate + re-apply idempotent).
- Subset `-k "edge or device or trial or session_scheduled or test_de_ or devices_gc or teach_rec"` (1001 tests): **998 passed, 3 skipped, 2 failed** →
  - `test_de_channel_seq::test_the_hard_denials_are_the_hosts_spelling` — fixed (⊕ edit: it now also reads the host's `profiles.rs` / `test_replay.rs`, where S1-G spells `profile_missing`/`profile_unavailable`/`account_mismatch`) → file 26/26 green. Depends on S1-G's uncommitted host files.
  - `test_rc6_recording_bind_trial::…::test_mode_b_trial_replays_taught_recording` — **pre-existing**: red on a clean detached worktree at HEAD `5f65119` (not_ready). Not caused by this slice → ledger.
- `ruff` clean; `scripts/lint-guardrails.sh --staged` (temp index, my files) ALL CLEAN; largest files: trial_runner 498, jobs 498.

## 5. Decisions (autonomous, for spec §D-19)

- AD-S1D-1: `replay_test` per-step results travel as an uploaded `replay-report.json` (+ one screenshot), not in `result_ref` (contract `EdgeJobResultRef` is closed) — no contract change.
- AD-S1D-2: probes pin the job to the runner's freshest machine holding `replay_web`; runner = schedule creator, else workflow owner.
- AD-S1D-3: lead time / login wait = `tenant_config` keys `devices.session_probe_lead_minutes` (30) / `devices.login_wait_minutes` (240); no admin UI yet (debt).
- AD-S1D-4: pre-firing trigger = the existing device housekeeping loop (`devices_gc`, 5 min) + a re-assert at the firing; never blocks a firing (the run parks `awaiting_login`).
- AD-S1D-5: one notice per probe row (offline then login_required for the same probe is NOT re-notified); a parked run notices once per (run, step) (inbox task de-dup).
- AD-S1D-6: FPT Chat address = sub if it is an e-mail, else `notify_recipients` `owner` row of the workflow; none ⇒ inbox only (logged).
- AD-S1D-7: test-replay route permission = `devices.link` + teach-session ownership (404).
- AD-S1D-8: `open_login` is raised only from probes in this stage (a parked replay already leaves its sign-in tab open).

## 6. REQUESTS TO OTHER OWNERS

1. Orchestrator / owner of `services/api/routes_teams_trial.py`: pass `teach_session_id=session_id` in `run_kwargs` for Mode B (one line) — until then the trial gets `device_evidence: missing` for machine steps.
2. S1-G (host): implement §1 frames; report profile problems as `degraded` + `profile_missing|profile_unavailable`; account mismatch as `degraded account_mismatch` on `replay_web` (hard denial server-side) and in `replay-report.json` for `replay_test`.
3. S1-C: confirmed — `profile`/`map_item`/`dynamic_params` on the device child's `inputs` is what `edge_dispatch` reads; probe targets read the compiled `{kind: map, map.body.device}` shape and `map_step.profile_key` (reused, no copy).
4. S2 FE (T-9/T-10): `DeviceTestReplay.device_evidence` on trial results: `{status: pass|stale|missing, test_replay_id?}` ⇒ "Bước … chưa chạy thử" / "đã đổi, chạy thử lại".
5. Contract (orchestrator): optional `$defs` for the three payloads (§1) in `edge-job.schema.json`; optional `GET /devices/probes/{id}` (S0-A OQ).

## 7. Debt (for the ledger)

- P2: stale-run reaper (`_app_bootstrap._STALE_RUN_REAP_SECONDS` = 4 h from `started_at`) can fail a run still inside its 4 h login wait / overnight O-5 wait — reaper should skip runs with a live machine job / `awaiting_login`.
- P3: lead/login-wait tenant keys have no admin UI (memory "admin UI for config").
- P3: no user ↔ e-mail directory; FPT Chat for manual probes without a workflow owner row is inbox-only.
- P3: `edge_test_replays.param_schema_hash` default `''` exists only to keep S0-B's raw-insert tests valid; code always sets it.

- P2 (pre-existing): `test_rc6_recording_bind_trial::test_mode_b_trial_replays_taught_recording` red on clean HEAD 5f65119 (Mode B returns not_ready).

## 8. Versions (G3)

croniter 3.0.4 (Context7 `/pallets-eco/croniter`: `get_next/get_prev(datetime)` on tz-aware start — current API), prometheus_client 0.26.0, temporalio 1.30.0 (`ApplicationError(type=…, non_retryable=True)` as already used), jsonschema 4.26.0 (tests). No new dependency.
