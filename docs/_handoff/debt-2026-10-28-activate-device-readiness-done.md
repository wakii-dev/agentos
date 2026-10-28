# debt-2026-10-28 — activate device readiness (TD-1925) + TD-0382 investigation — done

Branch `fix/activate-device-readiness` (stacked on `fix/debt-2026-10-28`, MR !88). Not committed.
Harness: **Validation / Governance** (activation gate). No kind/cluster run.

## TD-1925 — activate refuses a machine step a real run could not replay

**Verdict:** fixed (server gate + `/validate` checklist).

**Root cause.** `services/runtime/ai/device_step.py::compile_device_step` (docstring, ~L130)
emits a `rec_pending_*` recording id as-is: "the run then fails the step with
`recording_missing`". `services/api/routes_teams_activate.py::activate` had no check on
machine steps, and the only evidence check (`trial_device_evidence.device_evidence`) fed the
Mode-B trial and the opt-in publish gate — so with the gate OFF (default) an untaught /
never-test-replayed step activated and broke at the first run (silent until run).

**Fix (one rule, no second copy).**
- `services/runtime/ai/trial_device_evidence.py`: the trial's evidence selection is extracted
  to `_fresh_pass(...)` (newest PASS of this step, of its bound recording, at the recording's
  current version + param-schema hash; a download's pass must carry its file). `device_evidence`
  now calls it (behaviour unchanged). New `device_step_readiness(skill, …)` →
  `None` (no device op) | `{"status": "unrecorded"|"missing"|"stale"|"pass"}`; covers BOTH
  device ops (download `fetch` and recorded form submit `tool_call`, `device_recording_ops`):
  - `unrecorded`: no real recording (`rec_pending_…`/empty), or the bound row is gone /
    `archived` / `needs_rerecord` / has no steps — exactly the `replay_payload` refusals;
  - `missing` / `stale`: from `_fresh_pass` (same rule the trial and Portal gate use);
  - `pass`: a fresh passing test replay, or the recording is its skill's live (`active`) version.
- `services/api/_activate_device_readiness.py` (new, 77 LOC): maps verdicts to contract
  issues `DEVICE_STEP_NOT_RECORDED` / `DEVICE_STEP_NOT_TESTED` (VN message names the step and
  says what to do: record on Cowork / "Chạy thử bước này"), `where = team_proposal.skills.<id>`.
- `services/api/routes_teams_activate.py`: called in `activate` (after
  `_contract_issues_for_session`, which binds taught recordings in place) and in
  `/validate` — same pattern as `_intake_activate_sample_gate`. Always on.
- `services/api/_teams_contract.py`: both codes added to `_HARD_CONTRACT_CODES` → 422
  `WORKFLOW_CONTRACT_INVALID` problem+json with the named `errors[]`.

**Autonomous decision (needs B sign-off — Open Question).** A recording whose
`skill_recordings.status = 'active'` counts as ready without a session test replay. Reason:
the platform-made page-reader recording of cowork-sheet-row-enrich **O1**
(`page_read_plan_recording.provision`, created `active`) has no test replay by design, and the
ledger row states O1 must not be affected. Proven load-bearing: with the `active` rule
disabled, `test_page_read_plan.py` / `test_page_read_chat_integration.py` /
`test_row_enrich_stage4_retry.py` fail with `DEVICE_STEP_NOT_TESTED` at `/activate`.
Taught Cowork recordings are written `draft` (`routes_device_recordings.py:259`,
`recording_lifecycle.py:169`); `active` is only set by the platform provisioner or an explicit
promote/rollback (`routes_recording_versions.py:219`). If B prefers an explicit
"platform-made" marker over the status, that is a schema change (follow-up).

**Files changed.** `services/runtime/ai/trial_device_evidence.py` (165 LOC),
`services/api/_activate_device_readiness.py` (new, 77), `services/api/routes_teams_activate.py`
(398 ≤ 400), `services/api/_teams_contract.py` (475 ≤ 500),
`services/tests/test_activate_device_readiness.py` (new, 187 ≤ 800). Ruff clean on all.

**Tests** (PG :5434, lock, `-n 0`):
- New `test_activate_device_readiness.py`: **9 passed** (7 rule/issue tests on real PG,
  2 route tests: real `/teach/{sid}/activate` → 422 `DEVICE_STEP_NOT_RECORDED`, session not
  activated; `/validate` blocking lists the same code).
- Red when reverted (each run then restored, 9 passed again):
  - drop the call in `activate` → `test_activate_refuses_an_untaught_machine_step` FAILED (1 failed, 8 passed);
  - drop the two codes from `_HARD_CONTRACT_CODES` → both route tests FAILED (2 failed, 7 passed);
  - `device_step_readiness` returns `pass` without the pending/evidence checks → 9 failed.
- Affected suites (38 files: every test that hits activate/validate + every test with a
  device-recording draft, incl. `test_teach_rec_trial.py`, `test_teach_rec_s3k_evidence.py`
  for the `_fresh_pass` refactor): chunk 1 **274 passed, 1 failed**, chunk 2 **324 passed**.
  The 1 failure is `test_rc6_recording_bind_trial.py::…::test_mode_b_trial_replays_taught_recording`
  — **red on clean `origin/ci` f5a34f55 and on branch base 8be96255** (worktree proof), already
  ledgered (TD-0659 / TD-0690 / TD-1605). Not caused by this branch.

**"13 test files activate untaught drafts" — not reproduced.** No existing test failed under
the new gate except via the O1 case above (handled by the `active` rule). The tests that
activate drafts with `rec_pending_*` steps either replace the activate implementation with a
double (`test_teach_rec_s2l_activation.py`) or never reach the real `activate`; the device-step
tests (`test_teach_device_steps.py`, `test_device_action_step.py`) build definitions directly.
So no existing test needed rewriting; the ledger count is stale.

**Follow-up fixed (coordinator request): submit steps in the trial / Portal gate.**
Before: Portal's gate `teachDraftModel.ts::deviceEvidenceProblem` treats `tool_call`
(recorded form submit) steps as device steps, but `device_evidence` read only
`device_fetch_ops`, so a submit step's trial row never carried evidence ⇒ the Portal stayed
locked ("chưa chạy thử") even after a passing "Chạy thử bước này".
Fix: `trial_device_evidence.device_evidence` now reads `device_recording_ops` and judges with
the same `_fresh_pass` (`need_file=False` for a submit); a submit's pass returns
`({}, {"status": "pass", "test_replay_id"})` (no frame, no file read). One rule for trial,
activate (`device_step_readiness`) and Portal.
Boundary: FE type `teachApi.ts:169` `device_evidence?: {status?, test_replay_id?}` read on the
trial row matched by `skill_id` ∈ {card.id, skill_spec.skill_id} — BE emits exactly that shape
on `results[].device_evidence` (row `skill_id` = card id) ⇒ **no FE change**.
Tests: `test_teach_rec_trial.py` +2 (`device_evidence` of a submit: missing → pass without a
file; Mode-B `run_real_trial` row of a submit carries `{status: pass, test_replay_id}`) —
10 passed; **red when reverted** (back to `device_fetch_ops`): 2 failed, 8 passed. Regression
set (9 trial/device/activate files): 114 passed, 1 failed = pre-existing `test_rc6…` (see
above). FE: `teachDeviceGate.test.ts` +1 case pinning the submit-step shape (pass ⇒ gate open,
missing ⇒ locked naming the step) — vitest 6 passed, `tsc --noEmit` 0, eslint 0 (run with
the main checkout's `node_modules` symlinked, removed after). The FE case pins the contract;
FE code is unchanged, so its red-when-reverted proof is the BE pair above.
Sizes: `trial_device_evidence.py` 165, `test_teach_rec_trial.py` 240, `teachDeviceGate.test.ts` 79.

**Still needs real-app / kind proof.** Cowork checklist "Còn: dạy bước 2 · thử bước 2" from
R-10 is not built (Cowork shows the 422 `errors[]` from the server only); E2E on kind:
teach a device step, activate before testing → 422 named step; run "Chạy thử bước này" → activate OK;
O1 sheet row enrich still activates.

**Proposed ledger text.**
- TD-1925 → `Done (fix/activate-device-readiness: gate trial_device_evidence.device_step_readiness → _activate_device_readiness, codes DEVICE_STEP_NOT_RECORDED/NOT_TESTED in _HARD_CONTRACT_CODES, activate + /validate; 9 tests red-when-reverted; trial device_evidence cũng báo bước gửi biểu mẫu (tool_call) qua cùng _fresh_pass ⇒ Portal mở cổng sau lần chạy thử đạt, +2 pytest +1 vitest; O1 kept via recording status 'active' — OQ B; Cowork checklist UI + kind E2E còn lại)`.
- NEW P3 (product, B): "Readiness coi bản ghi `status='active'` là đã chứng minh (O1 page reader). Cân nhắc cột đánh dấu bản ghi do nền tảng tạo thay vì dựa vào status."
- NEW P2 (ui/cowork): "R-10 phần Cowork: checklist 'Còn: dạy bước N · thử bước N' đọc `blocking[]` của `/validate` (DEVICE_STEP_*)."

## TD-0382 — `runs.workflow_version_id` NOT NULL (investigation only, no code change)

**Writers of `runs` (grep `INSERT INTO runs` / `COPY runs`, all of `services/` + `scripts/`):**
1. `services/runtime/store.py:300 create_run` — the only production writer. Callers:
   `routes_runs.py:208`, `executor.py:157,171`, `workflow.py:762`, `triggers/spawn.py:133`,
   `intent/dispatch.py:284`, `cross_domain/enterprise_service.py:182`. Pins via
   `workflow_versions.pin_for_run` → `ensure_pin`: published ⇒ latest published version,
   else a snapshot version row. Returns `None` **only** when the `workflow_id` is not in
   `workflows` — and then the `runs.workflow_id` FK rejects the INSERT anyway. ⇒ **create_run
   can never commit a NULL today.**
2. `services/runtime/etl_v2/plan_knowledge.py:219` (v2 → v3 ETL, generic insert
   `etl_v2/engine.py:234`) — **writes NULL on purpose** ("v2 runs never referenced
   workflow_versions.id"); its `run_steps` spec follows.
3. `scripts/e2e/external_e2e_inpod.py:67 new_run` — raw INSERT without the column ⇒ NULL
   (E2E helper, in-pod).
4. Tests: 40 files / 46 raw `INSERT INTO runs` in `services/tests/`; only 4 set
   `workflow_version_id` (`_de_support.py`, `test_issues_api.py`, `test_issues_store.py`,
   `test_usecase_seed_ownership.py`) ⇒ **36 test files write NULL** and would fail under NOT NULL.

**Fresh migrated test DB (PG :5434, `pg_store` clone):** `runs` = 0 rows, NULL = 0
(`workflows` 0, `workflow_versions` 0). NULLs exist only where the v2 ETL ran (kind/CI) or the
e2e helper / tests wrote them.

**Proposal (B: legacy v2 runs are not migrated — "bỏ đi, làm lại mới"):**
1. ETL: delete the `runs` and `run_steps` `EntitySpec`s from `etl_v2/plan_knowledge.py`
   (and the `"runs"` group in `etl_v2/plan.py` `GROUPS`, `source_sample.py` fixtures), so no
   writer can produce a NULL again.
2. `scripts/e2e/external_e2e_inpod.py new_run`: go through `store.create_run(...)` (or pin
   via `workflow_versions.pin_for_run` and insert the id) instead of a raw INSERT.
3. Tests: one shared helper (e.g. extend `_de_support`'s pinned insert, or call
   `store.create_run`) and move the 36 files to it — a mechanical, separate MR.
4. Migration, appended in `services/runtime/migrations/_core_ddl_lifecycle.py` `RUNS` after
   the CREATE (idempotent; `SET NOT NULL` is a no-op when already set):
   `ALTER TABLE runs ALTER COLUMN workflow_version_id SET NOT NULL;`
   It FAILS LOUD if any NULL row remains — that is intended. Before it runs on an env that
   loaded v2 runs, those rows must be removed by a **separate, B-approved, one-off data step**
   (NOT written here, per brief). Data that step would drop: every `runs` row with
   `workflow_version_id IS NULL` (= the ETL-carried v2 shifts newer than the ETL cutoff, plus
   any e2e-helper rows) **and everything hanging off them by FK**: `run_steps`, `runs.parent_run_id`
   children, and run-keyed rows that inherit tenant from `runs` (`run_stream_events`,
   run summaries `run_summary.py`, `issues`/approvals/`edge_jobs.run_id` referencing them —
   to enumerate with `SELECT conrelid::regclass FROM pg_constraint WHERE confrelid='runs'::regclass`
   on the target env before deciding cascade vs. explicit delete). Also update
   `_schema_assert.py` if it should assert nullability, and drop the "deliberate deviation"
   comment in `_core_ddl_lifecycle.py`.
5. Test that is red when reverted: insert a run without `workflow_version_id` ⇒
   `NotNullViolation`; and `create_run` on an existing workflow still succeeds.

**Proposed ledger text (TD-0382):** `Open — investigated 2026-10-28: only production writer
store.create_run always pins (NULL impossible: ensure_pin None ⇒ FK fails); NULL writers =
v2 ETL runs spec (by design), scripts/e2e/external_e2e_inpod.py, 36 test files. Fresh DB 0
NULL. Plan in docs/_handoff/debt-2026-10-28-activate-device-readiness-done.md §TD-0382:
drop ETL runs/run_steps specs, route e2e helper + tests via create_run, then SET NOT NULL;
v2 NULL runs deleted by a separate B-approved data step (B: không migrate run v2).`
