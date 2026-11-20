# recording-screenshot-evidence — Stage 1 done

> Plan: docs/specs/recording-screenshot-evidence.html · Handoff: docs/_handoff/recording-screenshot-evidence.md

## Agent B — extension + portal

Deliverables: T-1 (extension half), R-9, T-3 / R-8. No commit.

### Files changed
- `apps/cowork-extension/src/steps.ts` — `RECORDED_ACTIONS` += `"screenshot"` (appended after `capture_page`, same order as `_schemas.py`); new `firstUnreplayable(steps, from, replayable, stopBeforeSeq?)`.
- `apps/cowork-extension/src/replay.ts` — R-9: before ANY CDP command, `runLoop` refuses the run when a step it would reach is not in `REPLAYABLE_ACTIONS` (`screenshot` is not) → `{status:"failed", reason:"unsupported_action:screenshot", failed_step_seq:<seq>}`. Generic: `new_page`/`close_page`/`wait_manual` now also refuse up front instead of after earlier steps ran. Test replay ignores steps from its stop point on; a held run (R-13) counts the steps after the pause. 487 LOC (≤500).
- `apps/cowork-extension/src/record-report.ts` — `PLATFORM_ONLY_ACTIONS = ["capture_page","screenshot"]`: a page-reported `screenshot` step is dropped (a page must not make the server picture it).
- `apps/cowork/src-tauri/src/jobs.rs` — host `RECORDED_ACTIONS` += `"screenshot"` (REQUIRED: `tests/native_bridge.rs::the_recorded_step_format_is_the_servers` pins Python ⇄ Rust ⇄ steps.ts). `web_scope.rs` unchanged (a screenshot job is refused by the extension anyway; `ARTIFACT_ACTIONS` would only matter for device read/write classification). `record.ts` unchanged.
- `services/ui-v2/src/lib/recordingApi.ts` — label `screenshot` → "Chụp ảnh"/"Screenshot"; contract constants `SCREENSHOT_ACTION`, `SCREENSHOT_SCOPES`, `SCREENSHOT_DEFAULT_SCOPE="full_page"`, `SCREENSHOT_NAME_PATTERN`, type `ScreenshotFields {name, scope, mask}`.
- `services/ui-v2/src/components/recording/stepEditorModel.ts` — `makeScreenshot` (unique `screenshot-<n>`, `full_page`, timeout 30), `insertAfter`, `setScreenshot`, `maskText`/`setMaskText`, `screenshotIssues` (`name_pattern` | `name_duplicate` | `selector_missing`), `toPayloadSteps` cleans screenshot steps (selectors only for `element`, empty mask lines dropped, no `mask` key when empty).
- **new** `services/ui-v2/src/components/recording/ScreenshotStepCells.tsx` (128 LOC) — row cells: Tên ảnh, Chụp (scope select), Dấu nhận biết vùng chụp (element only), Vùng che (textarea), "Chỉ chạy trên trình duyệt của máy chủ, không chạy trên Cowork.", inline errors (`role=alert`, `aria-invalid`, `aria-describedby`).
- `services/ui-v2/src/components/recording/StepEditorTable.tsx` (215 LOC) — studio host: ImagePlus icon button "Chèn bước chụp ảnh sau bước N / mốc đăng nhập" on every step row + login marker; screenshot rows render `ScreenshotStepCells`. Teach host unchanged (no insert: `PUT /recordings/{id}/steps` refuses invented seqs — `prepare_step_list`).
- `services/ui-v2/src/components/recording/StepTeachCells.tsx` — teach host shows `<name>.png` for a screenshot step.
- `services/ui-v2/src/pages/RecordingStudioEdit.tsx` — wires insert/edit; Save disabled + "Sửa lỗi ở các bước chụp ảnh trước khi lưu." while any issue.
- i18n: `src/i18n/en/teach.json` (+18 ids, desc updated), `src/i18n/vi.json` regenerated (`npm run i18n:extract`, 6284 ids; baseline unchanged, 0 literals).
- Guides: `docs/guide/user-guide.html` (Sửa các bước: step + 2 callouts + 2 control rows), `docs/guide/agentops-user-guide.html` (§s3-step-list paragraph).
- Tests: `apps/cowork-extension/tests/{replay,steps,record}.test.ts` (+6), **new** `services/ui-v2/src/components/recording/RecordingStudioScreenshot.test.tsx` (5).

### UI behaviour
Recording Studio → Sửa các bước (`/recording-studio/:skillId/recordings/:recordingId/edit`, no new page/route/nav): insert after any step or the login marker → "Chụp ảnh" row named `screenshot-1`, scope Cả trang; edit name/scope/selector/mask; invalid name / duplicate / element without selector ⇒ error under the row + Save locked. Payload via existing `recordingApi.updateRecording` (seq renumbered): `{action:"screenshot", name, scope, selectors:[] | [sel], mask?}`.

### Test commands + counts
- `cd apps/cowork-extension && npx vitest run` → **337 passed / 19 files** (with agent A's `_schemas.py`; before it landed the drift test was red as designed). `npm run lint` clean, `npx tsc --noEmit` clean.
- `cd apps/cowork/src-tauri && cargo test --test native_bridge` → 9 passed; `cargo test --lib` → 522 passed; `cargo fmt --check` clean.
- `cd services/ui-v2 && npm run check:fe` → exit 0 (eslint, tokens 0, i18n ids=6284 en=6284 literals=0, tsc, tsc e2e). `node scripts/lint-copy-jargon.mjs <touched>` → 0.
- `cd services/ui-v2 && npm run test` → **2749 passed, 2 failed** — both PRE-EXISTING (same 2 fail in a clean worktree at origin/ci `61751429`): `Approvals.test.tsx` "có summary ⇒ dùng summary làm tiêu đề…" and `auditEventCatalog.test.ts` "MỌI loại sự kiện BE ghi đều có nhãn riêng (#1675)".

### For the orchestrator / agent A
- The Studio save route `PUT /skills/{id}/recordings/{id}` (`routes_recording_versions.py::recording_update` → `copy_on_write`) does NOT run `RECORDED_STEPS_ARRAY_SCHEMA` nor the name-uniqueness rule; R-1 "rejected on save" holds server-side only on `PUT /recordings/{id}/steps` (`prepare_step_list`) unless A/api adds it there. The FE blocks invalid steps, but the server should too (not in B's file list).
- Device lane reason reaches the UI as `unsupported_action` → "Bản ghi có thao tác Cowork chưa hỗ trợ." (`deviceTestReplayApi.ts`, existing). A server-side refusal before dispatch (`edge_dispatch.py`) would be earlier still — not in B's scope.

## Agent C — W1-02 evidence_files

Deliverable: T-5 / R-5. No commit.

### Files changed
- `services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json` — `wf_ams_w1_02` **1.12.3 → 1.12.4** (only workflow touched; W1-01/03/04 unchanged).
- `services/tests/fixtures/workflow_golden/wf_ams_w1_02.jsonl` (+3 cases), `wf_ams_w1_02_broken.jsonl` (+1 case).
- `services/tests/test_s1_w1_02_pic_evidence.py` (+5 tests / 4 parametrized cases, card test and input test updated; 493 LOC).
- NOT changed: `packs/drafts/` and `packs/authoring/ams-w1-ticket-coordination.json` (see "Pack source" below).

### Pack source (deviation from the handoff, recorded)
The W1 finished pack is NOT draft + overlay any more: overlay W1-02 = 1.7.1, finished = 1.12.3 (12+ commits edited the
finished pack directly since #1774/#1831, see `ams-w1-auto-access-monitor-1945-done.md`); the AMS drafts are stale too
(`pack_from_template.finished()` over the on-disk drafts drifts on all 7 AMS packs) and the xlsx is not on this machine.
Rebuilding would revert that work, so the change is made in the finished pack, the same way as those commits.
`test_w1_02_in_the_finished_pack_is_what_the_finisher_builds` and `test_s3_w2_pack::test_the_finished_pack_is_the_draft_plus_the_overlay`
are red before and after. Needs a `kind::tech-debt` issue: back-port W1 into draft + overlay (needs the workbook).

### Contract (A → C, unchanged): input `evidence_files`
`{"name": "evidence_files", "type": "array", "required": false, "advanced": true, "handoff_only": true}` — list of
`{ref, filename}`; `ref` = `minio://…` written by a run of the hand-off chain (the hub's `_require_own_file` still decides),
`filename` = the Jira name (caller may rename). `evidence_ref` / `evidence_filename` unchanged; both may be sent together.

### Step shape
- `s02d_evidence_check` (column_derive, guard `evidence_ref or evidence_files`): reads ticket attachments (read before
  the approval) + both inputs; ref/filename trimmed; derives `wanted` (single image first, then the list),
  `wanted_unique` (exact `{ref, filename}` repeats collapsed), `incomplete`, `name_conflicts`, `evidence_problem`,
  `evidence_due` = images whose filename the ticket does not have. `evidence_attached` kept as before.
- **new** `s04d_evidence_items` (column_derive, depends_on `s04c_actor` + `s02d_evidence_check`, same guard): one item per
  due image `{key, monitor_email, ref, filename}`; when `evidence_problem` is set the value is a TEXT
  ("Không đính kèm ảnh bằng chứng: …") instead of a list.
- `s05_approval.depends_on` += `s04d_evidence_items` (the card lists one attachment row per image).
- `s06a_jira_add_attachment` (same skill `mcp_jira_files_write_jira_add_attachment@1.0.0`, same actor `${item.monitor_email}`):
  guard `evidence_ref or evidence_files`, `for_each.over = ${s04d_evidence_items.rows_derived.0.evidence_items}`,
  `max_items` 1 → 20, `file_ref = ${item.ref}`, `filename = ${item.filename}`, mime `image/png`, `on_item_error: fail`.

### Decisions
- Absent or `[]` list and no `evidence_ref` ⇒ s02d/s04d skipped, s06a runs 0 items, no call, run as before.
- Exact duplicate `{ref, filename}` ⇒ attached once (lossless). Two DIFFERENT refs under one filename, an entry without
  ref or filename, or a non-object entry ⇒ fail loud with 0 writes: `over` resolves to text, `step_for_each.resolve_items`
  refuses it before any item runs; comment/fields/transition do not run (same outcome as the old "ref without filename").
  The step error only says "resolved to str"; the reason is in `s02d_evidence_check.rows_derived.0.evidence_problem` and
  `s04d…evidence_items`. Earlier refusal (at the hand-off) would need an item-shape/unique rule in
  `triggers/targets.py::check_declared_inputs` (not my file) — follow-up.
- A list from the old single path behaves as before: same 1 call, same arguments, same order.

### Tests
- Goldens (offline fake engine, `run_golden` via `test_s1_w1_pack._score`): new `evidence_files_empty_attaches_nothing`
  (0 images), `evidence_files_two_images_attached` (2 calls), `evidence_files_one_already_on_ticket_is_skipped` (1 of 2);
  old `evidence_attached_before_any_other_write` (1 image, unchanged); broken `broken_two_images_expects_one_attachment`.
  W1-02: 31 cases, 30 strict, rc 0 (the 1 non-strict, `pl_not_in_allowed_values_skips_pl` "không ghi PL đó", is red
  on HEAD too); `_broken`: rc 1, strict 0.0.
- **EKS Job NOT run**: `scripts/test-eks.sh` stopped at `kube context eks-agentos-dev not found` — `~/.kube/agentos-eks-dev.yaml`
  is missing on this machine and the `aws` CLI is not installed. Not green until the orchestrator runs:
  `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh services/tests/test_s1_w1_pack.py services/tests/test_ams_w1_02_ticket_view.py services/tests/test_s1_w1_02_pic_evidence.py services/tests/test_s3_w2_pack.py services/tests/test_s3_w2_golden.py -n 4`
- Offline stand-in (`pytest --noconftest`, no PG; branch vs a clean worktree at HEAD `36a849f2`, same command):
  - `test_s1_w1_02_pic_evidence.py test_s1_w1_pack.py test_ams_w1_02_ticket_view.py` → branch 9 failed / 63 passed;
    HEAD 10 failed / 55 passed. Branch list = HEAD list minus `test_new_inputs_are_declared_optional_advanced_handoff_only`
    (HEAD asserted 1.12.2 against a 1.12.3 pack). Same messages (W1-01 lint `shop_value` hand-off, `pl_all` in W1-03,
    generator structure, PL options).
  - `test_s3_w2_pack.py test_s3_w2_golden.py test_s1d_handoff_contract.py test_ams_w1_assignee_pl.py` → 5 failed / 111
    passed / 2 errors (PG fixtures) on both, identical list; `test_not_paid_reaches_khiemht_across_both_workflows`
    (INC-08.1 → W1-02 with `evidence_ref`, 1 attachment) passes.
- `scripts/pack_lint.py` W1: 1 finding on both HEAD and branch (W1-01 `s07c_action` hand-off `shop_value`, not W1-02);
  W2: 0. `scripts/check_pack_versions.py --base origin/ci` rc 0. `ruff` clean on the test file.

## Agent A — runtime

Deliverables: T-1 (Python schema), T-2 (server replay `screenshot` → PNG `minio://` ref, R-2), R-7 (mask), R-10 (metrics), T-4 (screenshot-only `browser_recording` fetch + library skill, R-3/R-4). No commit.

### Files changed
- `services/runtime/skill_types/_schemas.py` — enum += `screenshot`; shared `_SELECTOR_ITEM` (selectors + mask items); fields `name` (pattern only on a screenshot step, via `allOf`), `scope` (`viewport|full_page|element`), `mask`; `allOf`: screenshot ⇒ `name` required + `SCREENSHOT_NAME_PATTERN`; `scope=element` ⇒ `selectors` minItems 1. New `duplicate_screenshot_names(steps)` (uniqueness is not expressible in JSON Schema).
- **new** `services/runtime/replay/screenshot.py` (169 LOC) — `take_screenshot(page, step, *, minio_writer, timeout_ms, taken)`: `page.screenshot(full_page=…, mask=[…], timeout=…)` / element via `_resolve_locator` + `locator.screenshot(mask=…)`; fail loud (`ScreenshotError(RuntimeError)`) on bad/duplicate name, unknown scope, element missing, mask selector not buildable, PNG > `MAX_SCREENSHOT_BYTES` (5 MB), no `upload_ref` / upload error. Metrics (prometheus default registry, `devices/metrics.py` pattern): `agentos_replay_screenshot_total{outcome=ok|invalid|element_not_found|mask_invalid|too_large|upload_unavailable|error}`, histogram `agentos_replay_screenshot_bytes`. `screenshot_table(shots)` → DataFrame `name, ref, filename, size_bytes, sha256`.
- `services/runtime/replay_engine.py` — one `elif action == SCREENSHOT_ACTION` dispatch (appends to `result.screenshots`); a failing shot goes through the generic step-failure branch (failure screenshot, `status=failed`, stop). 732 → 730 LOC (import lines compacted; ratchet ceiling 732 holds).
- `services/runtime/browser_worker_artifacts.py` — `_MinIOArtifactWriter.upload_ref(name, body, content_type) -> "minio://<platform bucket>/tenants/<t>/runs/<run>/browser/<12hex>-<name>"`, raises when no client/run/tenant/bucket or `put_object` fails; registers the artifact row best-effort. `upload` unchanged in behaviour (shared `_key` / `_register`).
- `services/runtime/browser_worker.py` — `EvidenceBundle.screenshots: list[dict]`; `_fetch_via_recording` passes the replay entries that carry a `ref` (failure shots excluded). 568 LOC (= ceiling).
- `services/runtime/activities/recording_fetch.py` — no download + ≥1 shot ⇒ `fetch_data[op] = screenshot_table(shots)`; a download still wins; neither ⇒ `RuntimeError("… downloaded no file and took no screenshot")`.
- `services/runtime/devices/step_noise.py` — a screenshot counts as a result step (`_RESULT_ACTIONS`): no `after_last_download` hint for/before it, it ends a typed-then-cleared span. **Deviation from §Design:** it is NOT added to `PASSIVE_ACTIONS` (that set only drives `repeated_passive`, which would hint two consecutive shots as noise). "Passive / no write commit point" holds because `write_commit_point.STATE_CHANGING_ACTIONS` does not list it (test pinned).
- `services/runtime/workforce_seed/packs/library-report.json` 1.4.0 → 1.5.0: `web_capture_by_recording@1.0.0` — `skill_type fetch`, L0, `credential none`, params `recording_id` (required) + `dynamic_params` (optional), one op `{kind: fetch, source: recording, access_method: browser_recording}`, output table `screenshots`; no library key (referenced by `skill_ref`). Contract case added to `packs/trials/library-report.json` (fetch_data snapshot + a refused malformed usage). `specs/fetch_sources.py` unchanged (not needed).
- Tests: **new** `services/tests/test_replay_screenshot.py` (fake page: scopes, entry shape, mask → locators, element missing ⇒ failure shot, > cap, no uploader, upload error, malformed/duplicate name, metric per outcome; `upload_ref` ref passes `parse_ref` + `require_tenant_ref` + run segment; noise hints; not a commit point; 2 `@pytest.mark.real` Chromium tests: PNG sizes per scope, mask pixel = #FF00FF read back via canvas, missing element). **new** `services/tests/test_recording_fetch_screenshot.py` (resolver table / fail-loud / download wins; real `BrowserWorker._handle` + `_fetch_via_recording` with faked playwright → `evidence.screenshots` → table; dead session ⇒ `awaiting_login`, replay never called; library entry shape + contract case + binding). `services/tests/test_skill_types_fetch_extended.py` += `TestScreenshotStep`.

### Contract shapes (final)
- Step: `{"seq", "action":"screenshot", "name": ^[a-z][a-z0-9-]{0,62}$, "scope"?: viewport|full_page|element (absent ⇒ full_page), "selectors": [≥1] when element, "mask"?: [{strategy, value}]}`.
- `ReplayResult.screenshots` / `evidence.screenshots`: `{name, filename: "<name>.png", ref: "minio://…", size_bytes, sha256}`. Note: `ReplayResult.screenshots` also still holds failure shots `{step_seq, minio_key}` (pre-existing shape, Studio test-run UI); `evidence.screenshots` keeps only entries with `ref`.
- Fetch output table `screenshots`: columns `name, ref, filename, size_bytes, sha256`.

### Versions
playwright (python) 1.59.0 pinned in `services/requirements.txt` (not changed); APIs used: `Page.screenshot(full_page, mask, timeout)`, `Locator.screenshot(mask, timeout)` — signatures read from the installed package. prometheus_client (existing).

### Test commands + counts
- `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh <new + replay/recording_fetch/schema/browser_worker/library tests> -n 4 -m "real or not real" -ra` → **NOT RUN**: `✗ kube context eks-agentos-dev not found (KUBECONFIG=~/.kube/agentos-eks-dev.yaml)` — this machine has no `~/.kube/agentos-eks-dev.yaml` and no `aws` CLI. **The EKS gate is still open** (it includes the 2 real-Chromium tests).
- Local, DB-free only (NOT the gate; `--noconftest -o addopts=--import-mode=importlib -m "not real"`): `test_replay_screenshot.py test_recording_fetch_screenshot.py test_skill_types_fetch_extended.py test_replay_engine.py test_recording_fetch.py test_tb_byot_awaiting_login.py test_library_contract_trial.py test_library_packs_trial_green.py test_library_versions_no_major_bump.py test_report_png.py` → **661 passed**. PG-backed tests (`test_browser_worker_*`, `test_s2a_library_defs` install, `test_replay_payload_origin`, …) need the EKS Job.
- `uvx ruff check` on every touched .py → All checks passed. `bash scripts/lint-guardrails.sh` (whole repo) → exit 0, no finding on touched files (size ratchet holds: replay_engine 730 ≤ 732, browser_worker 568 ≤ 568).

### Open issues (need a file outside A's list)
1. **R-1 "duplicate name rejected on save"** — `duplicate_screenshot_names` exists but no save path calls it: `devices/step_recordings.py::prepare_step_list` (after its `jsonschema.validate`) and the Studio save `routes_recording_versions.py::recording_update` (agent B: runs neither the schema nor this rule). Replay already refuses a repeated name at run time.
2. **Studio "Chạy thử" (test-run)** — `services/api/routes_recording_library.py::_TestRunArtifactWriter` has no `upload_ref`, so a test-run of a recording with a screenshot step fails loud ("không có kho tệp"). Needs a `upload_ref` there (its own test-run key prefix) for the Studio to preview shots.
3. **Library recording binding (T-6/T-7)** — `_fetch_via_recording` loads `skill_recordings WHERE id=recording_id AND skill_id=<skill_spec.skill_id>`; a library usage runs as `skill_id = web_capture_by_recording`, so the recording must be bound to that id (or the usage's own skill) for the replay to find it. Verify in the T-7 E2E before INC-15.1 wiring.

## Agent D — save validation + Studio test run

Closes agent A's open issues 1 (R-1 "rejected on save") and 2 (Studio test run with a screenshot step). No commit.

### Files changed
- `services/runtime/devices/step_recordings.py` (272 → 314 LOC, budget 500) — **new** `check_recorded_steps(steps)`: `RECORDED_STEPS_ARRAY_SCHEMA` + `duplicate_screenshot_names`, raising `StepRecordingError("recording_invalid")` whose message names the step by `seq` (`_schema_reason`; a broken screenshot `name`/`scope`/`selectors`/`mask` gets the editor's own Vietnamese wording from `ScreenshotStepCells.tsx`, any other schema break keeps the schema message). `prepare_step_list` now calls it on the client list (replacing its inline `jsonschema.validate`) and again on the rebuilt list it saves.
- `services/api/routes_recording_versions.py` (358 → 372, budget 400) — `recording_update` (Studio save, also `PUT /v2/skills/{id}/recordings/{id}`) runs `check_recorded_steps` when `recorded_steps` is sent, after the 404 owner check and before `copy_on_write`/UPDATE. **new** `_steps_refused(exc, field=)` = the ONE 422 envelope `[{loc:["body",<field>], msg, type:"recording_invalid", key, reason}]`, now used by both `recording_update` (`loc … "recorded_steps"`) and `put_recording_steps` (`"steps"`, unchanged shape).
- `services/runtime/browser_worker_artifacts.py` — **new** `put_object_ref(client, *, bucket, key, body, content_type) -> "minio://<bucket>/<key>"` (fail loud: no client/bucket raises, put error propagates) = the shared core of every `upload_ref`. `_MinIOArtifactWriter.upload_ref` uses it (behaviour unchanged; A's tests green).
- `services/api/routes_recording_library.py` (703 → 703 = ratchet ceiling) — `_TestRunArtifactWriter._key` (shared by `upload`/`upload_ref`, same `tenants/<t>/test-runs/<rec>/<12hex>-<basename>` key as before) + **new** `upload_ref` via `put_object_ref`; the ref's key passes `_valid_test_run_key`, so `test-run/file` can serve it. Lines kept at 703 by compacting the writer docstring/`__init__`, one import and one call's args.
- Tests: `services/tests/test_teach_rec_steplist.py` (+8: valid screenshot list saves; editor refuses bad name / duplicate / element-without-selector by step ×3; Studio save keeps a valid list; Studio save refuses the same 3 with 422 + nothing written), `services/tests/test_test_run_download.py` (+3: `upload_ref` contract under the test-run prefix, fails loud, real `take_screenshot` through the test-run writer). `services/tests/test_recording_lifecycle_v3.py` fixture `STEPS`/`EDITED_STEPS` made schema-valid (`goto`→`navigate`, `selector`→`selectors`) — it PUTs them through the Studio save, which now refuses non-schema steps.

### Decisions
- The Studio save runs the WHOLE recorded-step schema, not only the screenshot rules: every other recording writer already does (`recording_engine` stop, `routes_device_recordings`, `prepare_step_list`); the Studio save was the one gap. Consequence: a stored recording that is not schema-valid can no longer be re-saved from Studio unchanged (422 names the step). Legacy rows written by the old Studio save could be affected; none found in fixtures besides `test_recording_lifecycle_v3`.
- Example reasons: `Bước 2: tên ảnh chỉ gồm chữ thường không dấu, số và dấu gạch nối, bắt đầu bằng chữ, tối đa 63 ký tự.` · `Bước 5: tên ảnh 'a' đã dùng cho bước chụp 2 — mỗi ảnh cần một tên riêng.` (`reason=duplicate`, `key=<name>`) · `Bước 2: chụp một vùng cần dấu nhận biết của vùng đó.`

### Not done / follow-ups (outside D's files)
- FE: `recordingApi.recordingErrorMessage` maps a 422 to the generic "Không lưu được thay đổi." — the named server reason does not reach the Studio (the FE already blocks these cases before save).
- Test run: shots land in `test_result.screenshots` as `{name, filename, ref, size_bytes, sha256}` with no `download_url` (`_attach_download_urls` only covers downloads) and the Studio UI does not render `screenshots`; previewing shots needs FE + a URL per shot.

### Tests
- Offline, no DB (`--noconftest -o addopts=--import-mode=importlib -m "not real"`): `test_teach_rec_steplist.py test_test_run_download.py test_replay_screenshot.py` → **63 passed**; with A's offline list + `test_recording_engine.py test_recording_reveal_hover.py` → **715 passed, 1 failed** — `test_recording_reveal_hover.py::test_stop_keeps_reveal_hover_drops_incidental` (passes alone; red in that combined order on HEAD's `test_test_run_download.py` too: its `asyncio.run` leaves no current loop for `asyncio.get_event_loop()` — order artefact of `--noconftest`, not this change).
- Revert check: HEAD versions of the 3 code files ⇒ all 9 new refusal/upload_ref tests red (9 failed / 31 passed); restored ⇒ green.
- `uvx ruff check` on all touched .py → clean. `bash scripts/lint-guardrails.sh` (whole repo) → exit 0.
- **EKS Job NOT run** (no `~/.kube/agentos-eks-dev.yaml` on this machine). To run:
  `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh services/tests/test_teach_rec_steplist.py services/tests/test_teach_rec_steplist_api.py services/tests/test_test_run_download.py services/tests/test_recording_lifecycle_v3.py services/tests/test_recording_effect_api.py services/tests/test_teach_rec_pe_review.py services/tests/test_replay_screenshot.py services/tests/test_recording_fetch_screenshot.py services/tests/test_v2_recording_shapes.py services/tests/test_rbac_matrix.py -n 4 -ra`

## Senior review — Pass 1

> 2026-11-12. Reviewed the uncommitted diff of `feat/2029-recording-screenshot-evidence` against HEAD `36a849f2` (= `origin/ci`). Nothing was committed. Pre-existing reds were checked in a scratch worktree at `origin/ci`, which has since been removed.

### Scope
| Item | Status | Evidence |
|---|---|---|
| R-1 / T-1 schema + save rules | ✅ | `_schemas.py`; `step_recordings.check_screenshot_steps` (both saves); `test_teach_rec_steplist.py`, `test_skill_types_fetch_extended.py::TestScreenshotStep` |
| R-2 / T-2 replay → PNG `minio://` ref | ✅ | `replay/screenshot.py`, `upload_ref`; `test_replay_screenshot.py` (incl. 2 real-Chromium tests run locally) |
| R-3 / T-4 screenshot-only fetch | ✅ | `recording_fetch.py` + `test_recording_fetch_screenshot.py` |
| R-3 library skill `web_capture_by_recording@1.0.0` | ❌ | Not usable from a workflow. See P1-B. |
| R-4 saved session / `awaiting_login` | ✅ (existing path) | `test_recording_fetch_screenshot.py` dead-session case |
| R-5 / T-5 W1-02 `evidence_files` | ✅ | pack 1.12.4 + goldens. The offline failing list is HEAD's list minus one test. |
| R-6 / T-6, T-8 | not this round | waiting on OQ-1…OQ-4 |
| R-7 mask | ✅ | real-Chromium pixel test |
| R-8 / T-3 Studio editor + guides | ✅ | `check:fe` rc 0, vitest |
| R-9 Cowork refuses | ✅ | extension vitest 337/337 |
| R-10 metrics | ✅ | counter/histogram per outcome tests |
| T-7 E2E on EKS | ❌ not run | no EKS access on this machine |

### Boundary table
| Contract | Side A | Side B | Result |
|---|---|---|---|
| recorded step `action` enum + order | `_schemas.py` | `steps.ts` `RECORDED_ACTIONS`, `jobs.rs` `RECORDED_ACTIONS` | match (`native_bridge` 9/9, `steps.test.ts` drift test) |
| screenshot step fields | schema `name` (pattern on screenshot), `scope` enum, `selectors` minItems 1 when `element`, `mask[{strategy,value}]` | portal `makeScreenshot` / `cleanScreenshot` (`scope` always sent, `selectors` `[]` unless element, empty mask lines dropped, strategy `css`), `SCREENSHOT_NAME_PATTERN` | match |
| page-reported step | `record-report.ts` drops `screenshot` | server never records it | match |
| replay entry | `take_screenshot` → `{name, filename, ref, size_bytes, sha256}` | `EvidenceBundle.screenshots` (entries with `ref`; failure shots `{step_seq, minio_key}` excluded) → `screenshot_table` cols `name, ref, filename, size_bytes, sha256` | match |
| fetch output | `fetch_data[op]` table | library `outputs: [{screenshots, table}]` | match. Not reachable through `skill_ref` (P1-B). |
| W1-02 `evidence_files` | `[{ref, filename}]` (`handoff_only`, array) | `s02d` → `s04d.evidence_items[{key, monitor_email, ref, filename}]` → `for_each.over` → `file_ref=${item.ref}`, `filename=${item.filename}`, `mime image/png` | match |
| ref own-file check | key `tenants/<t>/runs/<run>/browser/<12hex>-<name>.png`, bucket `get_s3_bucket()` | `mcp_file_input._require_own_file` (run id as key segment ∩ chain) + `object_refs` (platform bucket, tenant prefix) | passes for any run in the hand-off chain |
| Studio test-run writer | `_TestRunArtifactWriter.upload_ref` → `tenants/<t>/test-runs/<rec>/…` | `_valid_test_run_key` | match |

### Findings
- **P1-A (fixed). Save validation was over-broad (agent D).** On HEAD, `recording_update` (Studio save, incl. `/v2`) checked no schema at all. `prepare_step_list` schema-checked only the list the client sent. Agent D added two things: the WHOLE `RECORDED_STEPS_ARRAY_SCHEMA` check to the Studio save, and a second whole-schema check on the rebuilt list, whose kept steps are the stored ones. A recording stored with legacy steps (`goto`, `selector`, `timeout_seconds: 0`, …) could then no longer be re-saved. Agent D also edited `test_recording_lifecycle_v3.py` only to get past that check.
  - Fix: new `step_recordings.check_screenshot_steps`. It validates only the `screenshot` steps against `RECORDED_STEP_SCHEMA` (name pattern, scope enum, selectors when `element`, mask shape) and checks that names are unique. It does not look at other steps.
  - Where each check runs now:
    - `recording_update` and the rebuilt list in `prepare_step_list` call `check_screenshot_steps`.
    - The client list in `prepare_step_list` keeps the whole-schema check (as on HEAD) through `check_recorded_steps` = whole schema + `check_screenshot_steps`.
  - `test_recording_lifecycle_v3.py` is restored to HEAD.
  - New tests: `test_the_studio_save_still_takes_a_list_it_never_schema_checked` and `test_the_step_editor_keeps_a_stored_step_it_did_not_schema_check_before`.
  - Revert check: with `check_screenshot_steps` turned into a no-op, 4 tests go red (Studio name/duplicate/selector ×3, editor duplicate). The editor's name/selector cases stay green through the whole-schema check on the client list.
  - Files: `services/runtime/devices/step_recordings.py`, `services/api/routes_recording_versions.py`, `services/tests/test_teach_rec_steplist.py`.
- **P1-B (open, needs B: owner model). `web_capture_by_recording@1.0.0` cannot run from a workflow.** It ships in pack 1.5.0 but no workflow uses it yet. Four things block it:
  1. `skill_library.resolve_step` embeds the library `spec_json`, so the run's `skill_spec.skill_id` is `"web_capture_by_recording"`. Nothing rewrites it per usage.
  2. `recording_fetch` uses that value as `worker_id`. `browser_worker._fetch_via_recording` then loads `skill_recordings WHERE id=? AND skill_id=worker_id`. `skill_recordings.skill_id` is an FK to `skills.id`, and the library row id is `web_capture_by_recording.<tenant>` (`library_row_id`), so no recording can match. Result: "Recording … not found".
  3. Session binding (`session_binding_resolver._recording_ids_by_worker`, `_session_worker_map`, `_session_key_for_worker`) is keyed by that same `skill_id`. Two usages in one workflow (INC-15.1: Web Promotion + Outbound, two portals, two sessions) collapse into one worker key, so a step can replay with the other portal's session.
  4. `UNIQUE(skill_id, version)` on `skill_recordings` means binding several recordings to one library row would turn them into "versions" of a single recording.

  Fixing this means deciding who owns a recording and its session for a library usage: a usage-scoped worker id, or authorising replay by the activated workflow's tenant-scoped `recording_id`. That relaxes the rule "a recording is replayed only by the skill it was taught for", so it is a design change, not a patch. It blocks T-6/T-7. R-3 counts as partial until it is decided.
- **P3 (not fixed).**
  - The Studio 422 reason does not reach the UI: `recordingErrorMessage` shows the generic text. The editor blocks these cases before saving.
  - Test-run shots have no `download_url` and the Studio does not render them (outside R-8).
  - `replay/screenshot.NAME_PATTERN` duplicates `_schemas.SCREENSHOT_NAME_PATTERN`. A test pins that the two are equal.
  - `agentos_replay_screenshot_*` series appear on `/metrics` only after the first replay imports the module.

### Checks
- Size ratchet holds:
  - `replay_engine.py` 730 ≤ 732
  - `browser_worker.py` 568 ≤ 568
  - `routes_recording_library.py` 703 ≤ 703
  - `routes_recording_versions.py` 373 ≤ 400
  - `step_recordings.py` 329 ≤ 500
  - `screenshot.py` 169
  - `ScreenshotStepCells.tsx` 128, `StepEditorTable.tsx` 215
- `bash scripts/lint-guardrails.sh` rc 0, with no finding on any touched file. This covers raw env reads and legacy names.
- No `inc15` / `promotion` / `outbound` names in production code. The only hits are pre-existing pack data and the word "promotion" in a lifecycle docstring.
- i18n: `check:fe` passes `check:i18n` (en == vi).
- Tokens: `bg-status-info-bg`, `text-status-err`, `border-line` (no raw palette).
- a11y: every control has an `aria-label`; `aria-invalid` + `aria-describedby` point at the `role=alert` list.
- Playwright: 1.59.0 pinned; latest is 1.65.1 (PyPI JSON, 2026-11-12). The installed signatures `Page.screenshot(full_page, mask, timeout)` and `Locator.screenshot(mask, timeout)` carry no deprecation note. Context7 was not used, so this is `unverified` against the 1.65 docs.
- `scripts/secret-scan.sh` on all changed + new files: BLOCK 0, WARN 0, INFO 1 → CLEAN. `uvx ruff check` on 16 .py files: clean.

### Tests run (local, no DB, after the fixes)
- `pytest --noconftest -o addopts=--import-mode=importlib -m "real or not real"` on 12 files → **705 passed**, including the real-Chromium tests. Files: `test_replay_screenshot`, `test_recording_fetch_screenshot`, `test_skill_types_fetch_extended`, `test_teach_rec_steplist`, `test_test_run_download`, `test_replay_engine`, `test_recording_fetch`, `test_tb_byot_awaiting_login`, `test_library_contract_trial`, `test_library_packs_trial_green`, `test_library_versions_no_major_bump`, `test_report_png`.
- `test_teach_rec_steplist.py` 27/27.
- W1 (`test_s1_w1_02_pic_evidence`, `test_s1_w1_pack`, `test_ams_w1_02_ticket_view`): branch 9 failed / 63 passed; `origin/ci` 10 failed / 55 passed. The branch list is the base list minus `test_new_inputs_are_declared_optional_advanced_handoff_only`, so no new reds. That includes `test_golden_passes_offline[wf_ams_w1_02]` (pre-existing).
- `services/ui-v2`: `npm run check:fe` rc 0; vitest 2749 passed / 2 failed. Both failures also fail on `origin/ci`, confirmed by running them there: `Approvals.test.tsx` "có summary ⇒ dùng summary…" and `auditEventCatalog.test.ts` "MỌI loại sự kiện BE…".
- `apps/cowork-extension`: vitest 337/337, `tsc --noEmit` clean.
- `apps/cowork/src-tauri`: `cargo test --test native_bridge` 9/9.
- `test_recording_reveal_hover.py::test_stop_keeps_reveal_hover_drops_incidental` fails in the combined order on both branch and `origin/ci`. It is an order artefact and pre-existing.

### Not run
- Every PG-backed test, which needs the EKS Job. `test_recording_lifecycle_v3.py` (29 errors without PG), `test_browser_worker_*`, `test_s2a_library_defs`, `test_teach_rec_steplist_api`, `test_v2_recording_shapes`, `test_rbac_matrix`, `test_s3_w2_*`, …
- T-7 E2E on EKS: no `~/.kube/agentos-eks-dev.yaml` on this machine.

## Agent E — recording-scoped replay (T-9)

Closes P1-B (R-11, B 2026-11-12). Harness: Security + Governance. Not committed.

### Design choices
- **Authority (R-11 i+ii)** lives in ONE new module, `services/runtime/recording_authority.py`. `authorize_recording_replay(store, recording_id, tenant_id, skill_spec)` refuses unless the running step's spec names the recording in a `browser_recording` fetch op AND the recording row is in the run's tenant. Refusal = `RecordingNotAuthorizedError` (⊂ `OperationError` ⇒ `non_retryable`, like `SessionNotBoundError`), with the reason in the message. `resolve_browser_recording_fetch_data` calls it per op BEFORE any session read. A lightweight test store (no `_conn`/`_fetchall`) skips only the row lookup (same carve-out as `_resolved_recording_params`).
- `BrowserWorker._fetch_via_recording` loads `WHERE id=%s AND tenant_id=%s` (job tenant = run chain) instead of `AND skill_id=worker_id`; a missing tenant fails closed. A direct `fetch_via_recording` DSL activity names its recording in its own inputs, so (ii) holds there by construction; (i) holds through this load.
- **Login identity = the recording's owner** (`skill_recordings.skill_id`, the worker the teaching session was bound to at capture), else the spec's skill id (no owner: provisional lane). The storage-state endpoint is unchanged: tenant = chain claim, session bound to that worker, BYOT `on_behalf_of` = session owner. For a self-taught skill, owner = spec skill id, so nothing moves.
- **Session by recording.**
  - Run start: `session_binding_resolver._recording_first_bindings` resolves priority 1 per recording USAGE, i.e. step × recording, not per worker. It returns `{session_ref: owner}`, so two usages on two portals give two entries.
  - Dispatch: `recording_fetch._recording_session_key(ctx, grant)` starts from the recording's own live `session_ref`. It no longer reverse-looks-up the `{session: worker}` map, which collided because both entries map to the library row. The pick is threaded into `ctx` under the owner, so `_build_recording_job` reads it as that worker.
  - Self-owned recordings keep the legacy fallbacks: the workflow snapshot, then the global binding.
  - A cross-skill (library) usage never falls back. No own session ⇒ `SessionNotBoundError`, or `awaiting_login` through the existing BYOT path. It never borrows the other usage's login.
  - `runner_session_for_worker(same_portal_only=True)` is used for cross-skill usages. BYOT substitutes only on the mapped session's portal; an unknown portal keeps the mapped key, so the vault refuses and the step parks.
- **Recording creation for a library usage: no migration, no API change.** `POST /skills/web_capture_by_recording.<tenant>/recordings/start` already works:
  - `ensure_skill_row` finds the library row in the same tenant.
  - The `workers` row is created idempotently.
  - Bind-on-capture binds the session to the library row id.
  - `recording_stop` numbers `version` = MAX+1 per owner, so `UNIQUE(skill_id, version)` is never hit. Several recordings simply sit under one owner; each usage picks its own by `recording_id` in the step params.
  - `skills.id` collision across tenants is still 409 (`SKILL_TENANT_MISMATCH`).
  - Gap (UI, out of scope): the portal has no picker that starts a Studio recording under the library row or fills the usage's `recording_id`. Today that is API/pack params.

### Files
- new `services/runtime/recording_authority.py` (156 LOC)
- `services/runtime/activities/recording_fetch.py`: per-op grant; `_runner_session_key` → `_recording_session_key`. 414 LOC.
- `services/runtime/session_binding_resolver.py`: `_recording_first_bindings` replaces `_recording_ids_by_worker` + `_resolve_session_from_recording`; `same_portal_only`. 450 → 395 LOC.
- `services/runtime/browser_worker.py`: tenant-scoped load. 568 → 567, within the ratchet.
- new `services/tests/test_recording_scoped_replay.py`
- `services/tests/test_recording_fetch_screenshot.py`: this branch's own fake asserted `(REC, WORKER)`, the rule R-11 replaces. It now asserts `(REC, TENANT)`.
- `services/tests/test_byot_runner_session_resume.py::test_dispatch_rereads_the_runners_bound_session` (PG) now seeds the `skill_recordings` row it dispatches. Without the row it is a recording outside the tenant, which R-11(c) refuses. The assertions are unchanged.

### Tests run (offline, `--noconftest`, no PG)
- `test_recording_scoped_replay.py`: 9 passed.
  - (a) a library step replays its bound recording.
  - (b) two usages ⇒ two sessions, both at run start and at dispatch.
  - (b) a revoked own session never borrows the other usage's session.
  - (b) BYOT stays on the same portal.
  - (c) another tenant ⇒ refused, `non_retryable`, zero session reads.
  - (c) not named by the step ⇒ refused.
  - (c) the worker load is tenant-scoped.
  - (d) a self-owned recording keeps its identity and the fallback.
- Revert checks:
  - browser_worker SQL ⇒ 2 red.
  - resolver one-recording-per-worker ⇒ 1 red.
  - dispatch worker reverse-lookup ⇒ 2 red.
  - authority checks off ⇒ 2 red.
- Existing suites: the same counts as before the change.
  - All passing: `test_recording_fetch` 30, `test_recording_fetch_screenshot` 12, `test_browser_worker_recording_cutover` 3, `test_browser_worker_session_fetch_errors` 7, `test_session_preflight_module_surface` 41, `test_real_trial_r11_r07` 23, `test_trial_runner` 15, `test_dataset_store_coverage` 7, `test_edge_dispatch_download_table` 11, `test_live_capabilities` 29.
  - With PG/vault reds both before and after: `test_browser_worker_evidence` 10 passed, 5 failed (`AGENTOS_DB_URL`); `test_browser_worker_replay_failloud` 2 passed, 2 failed (same cause).
- `uvx ruff check` on the 7 .py files: clean. `bash scripts/lint-guardrails.sh` rc 0, with no finding on the touched files. `scripts/secret-scan.sh` on the touched files: CLEAN.

### Not run (PG-backed, need `scripts/test-eks.sh`)
- `test_recording_scoped_replay.py::test_recording_scoped_bindings_on_postgres`: real SQL of `recording_rows` / two-usage bindings / tenant refusal.
- `test_d4_workflow_scoped_bindings.py` (24), `test_session_relogin_inherit.py` (14), `test_browser_recording_preflight.py` (8), `test_byot_runner_session_resume.py` (15), `test_mcp_person_session.py` (13), `test_service_session.py`, `test_rc6_recording_bind_trial.py` (2). These exercise the rewritten priority-1 SQL; every seeded recording there is self-owned, so the outputs should not change.
- `test_browser_worker_evidence.py` / `_replay_failloud.py`: the PG-vault cases.
- E2E (T-7).

### Open for the orchestrator
- Spec §Tasks T-9 status and R-3 (library skill ✅ in code). The spec was not edited by this agent.
- Optional: lower the `browser_worker.py` ratchet ceiling to 567.

## Senior review — Pass 2

> 2026-11-12. Focus: T-9 / R-11 (agent E), then the whole uncommitted branch against HEAD `36a849f2`. Nothing committed; git stash not used. No EKS / PG on this machine.

### Every path that replays a recording (Q1)
| Path | Before Pass 2 | After Pass 2 |
|---|---|---|
| `workflow.py:953` run_skill_spec → `recording_fetch.resolve_browser_recording_fetch_data` → `fetch_via_recording` → `BrowserWorker._handle` → `_fetch_via_recording` | `authorize_recording_replay` (tenant + named by the step) + load by tenant | same + load by tenant **and** `skill_id = job.worker_id` |
| `trial_recording.py:104` (Mode B trial, spec from the server-side team) | same resolver | same |
| DSL activity `@register("fetch_via_recording")` (`recording_fetch.py:150`): `session_key` + `recording_id` come from the step's own inputs; `job.worker_id = _session_worker_map[session_key]` | **no** authority call, load tenant-only ⇒ any same-tenant recording replayed on any mapped worker's login (**P1-C**) | load requires the recording's owner = the session's worker (as on HEAD) |
| `workers/fetch_worker.py` `FetchWorker` | no `recording_id`, never the recording branch; module says it has no production submitter | unchanged |
| Studio test run `routes_recording_library.py:468` | own path: `skill_id` + tenant SQL, vault read as the user | unchanged (not in T-9) |
| Device lane `edge_dispatch.py:165` `device_recording` | tenant-scoped `recording_facts`, not touched by this branch | unchanged |
| Preflight / probe (`session_preflight.browser_recording_bindings`, `session_vault_probe.py:199`, `devices/session_probe.py`) | binding resolution only, no replay | unchanged |

### Findings
- **P1-C (fixed). The load in `BrowserWorker._fetch_via_recording` lost its owner scope.** Agent E replaced `AND skill_id = worker_id` with `AND tenant_id = ?`. The R-11 gate only runs inside `resolve_browser_recording_fetch_data`; the direct DSL activity `fetch_via_recording` skips it. A step could then pair session K (mapped to worker W1) with any recording of the tenant. The owner scope costs R-11 nothing: the login identity is already the recording's owner (`grant_for`), and `_recording_session_key` threads `key → owner` into the map, so `job.worker_id == owner` on the gated path.
  - Fix: `browser_worker.py:282` loads `WHERE id=? AND tenant_id=? AND skill_id=?` (`job.worker_id`). Both the tenant and the owner are checked where the recording is loaded, on every path.
  - Test: `test_recording_scoped_replay.py::test_a_direct_replay_step_cannot_pair_a_recording_with_another_workers_login`. It goes red with the tenant-only SQL (revert run). The fakes in `test_recording_scoped_replay.py` / `test_recording_fetch_screenshot.py` now check the owner too, so they are stricter, not looser.
  - Size: `browser_worker.py` stays 567 ≤ 568.
- **P0 (pre-existing, fixed: G10 "P0 ⇒ fix now"). A caller of `POST /runs` could name the person a run acts for.**
  - How: `build_run_inputs` copied the client `inputs` as they were. `resolve_run_actor` ranks `_on_behalf_of` above `initiator`, and `_from_inputs` also reads a nested `_inputs`. The vault's BYOT gate compares the session owner with `on_behalf_of`. So `inputs: {"_on_behalf_of": "<teacher>"}` let any user with `runs.trigger` replay the teacher's personal login. This holds for self-taught and library usages alike, and breaks R-11 (d).
  - Also: `_run_chain` / `_session_worker_map` survived whenever the run-start map was empty, so the run's tenant could be spoofed for the R-11 (c) check.
  - Fix: new `session_runner_gate.SERVER_OWNED_RUN_INPUT_KEYS` = `_on_behalf_of, _inputs, _run_chain, _session_worker_map, _handoff`. `build_run_inputs` drops these keys, the same way it already drops `_param_clock`.
  - Coverage: `routes_v2_workflows` and `_chat_dispatch` go through `start_run`, so they are covered too. Schedules and hand-offs stamp `_on_behalf_of` server-side and never call `build_run_inputs`. `handoff.py` already strips `_` keys (`test_dwf_handoff`).
  - Test: `test_er2_run_execution_options.py::test_build_run_inputs_drops_client_supplied_server_owned_keys` (×2). It was red before the fix (reproduced) and is green now.
  - Needs a GitLab issue `kind::bug P1 area::security`, opened by the orchestrator. Not created here.
- **P2 (fixed). Manual runs carried `_run_chain` only when the run-start map was non-empty.** R-11 checks the tenant before the session. A library or self-taught usage with no live session at start would therefore have failed with "run carries no tenant" instead of the bind-session CTA (`SessionNotBoundError`). `build_run_inputs` now always sets `_run_chain = tenant` (`_run_start_service.py` 499 ≤ 500).
  - Residual: the schedule path (`workflow.create_scheduled_run`) still omits `_run_chain` when it has no eligible service session (`test_service_session.py:359` pins that). There the step fails loud but without the CTA. This was not changed.
- **P2 (open, needs B).** `service_eligible` delegation to the shared library row. A person who service-authorizes a session bound to `web_capture_by_recording.<tenant>` has delegated it to every library usage in the tenant: a direct `fetch_via_recording` step can pair it with another person's recording owned by the same row.
  - Pass 2 adds no new (recording, session) pairs: they are the owner's recordings × the owner's sessions, as on HEAD. But a library row is one identity shared by many people.
  - Options: refuse `service-authorize` on library rows, or scope the delegation to (session, recording).
- **P3 (open).**
  - `authorize_recording_replay` (ii) is tautological on the resolver path, because `rec_id` is read from the same spec. Its authority rests on the spec being the activated definition, which is server-side (`workflow.py`, `routes_teams_trial`).
  - The bind CTA's `worker_id` for a library usage is the library row id, not the step's `skill_id`, so the run page may not find the step. This is the UI gap agent E listed.
  - A stale test comment named the removed `_resolve_session_from_recording` (`test_browser_recording_preflight.py:158`). Fixed.

### Answers (Q2–Q5)
- **Q2 (who can make a step name a recording).** Anyone who can save a workflow definition / team spec in the tenant: workflow save does not check recording ownership. Before R-11, the same authors could set `skill_spec.skill_id` = the owner skill. Since the owner scope is back at the load, the reachable pairs are unchanged.
  - The storage-state endpoint (`routes_portal_catalog.py:329`) and `runtime_session_client` are unchanged: no diff. Its three gates hold: the chain claim, the session bound to the owner worker, and `on_behalf_of` = the session owner unless `service_eligible`. With the P0 fix, `on_behalf_of` is the authenticated initiator.
  - The new SQL (`recording_rows`, `_recording_first_bindings`) filters `tenant_id` and is parameterized.
- **Q3 (session collision).**
  - Run start: `_recording_first_bindings` gives one entry per usage (`{session_ref: owner}`).
  - Dispatch: `_recording_session_key` starts from the recording's own `session_ref`. It never uses the worker-keyed fallback for a cross-skill usage.
  - BYOT `same_portal_only=True`: an unknown portal keeps the mapped key, and the vault refuses.
  - A usage with no session gets `SessionNotBoundError`, never the other usage's login.
  - Tests: (b) ×3 in `test_recording_scoped_replay.py`.
- **Q4 (self-taught path).** Identity = `skill_spec.skill_id` = owner, same as HEAD. Session = the recording's live `session_ref`, then the snapshot, then the global binding, same as HEAD's priority order.
  - Differences:
    - Each recording of a spec now uses its own `session_ref`; HEAD used the first recording per worker.
    - A recording outside the tenant now fails `non_retryable` before any session read; HEAD failed later as a retryable `RuntimeError`.
    - The load SQL is HEAD's plus a tenant filter.
- **Q5 (tests).**
  - No assertion was removed or loosened in `services/tests` or `apps/cowork-extension/tests`. The one removed `assert` is the W1-02 version bump 1.12.2 → 1.12.4, and it now checks one more input name.
  - `test_byot_runner_session_resume.py` now seeds a `skills` + `skill_recordings` row, the recording A taught on `sess_a`. That is legitimate setup: R-11 (c) refuses a recording missing from the tenant, and HEAD's real replay needed the row too (`_resolved_recording_params`, which that test monkeypatches). The assertions are unchanged and the #490 behaviour is still exercised.

### Whole-branch sweep
- `uvx ruff check` on the touched .py files: clean.
- `bash scripts/lint-guardrails.sh`: rc 0. The 337 warnings are all pre-existing (test env reads), and none are on touched lines.
- `scripts/secret-scan.sh` on the touched files: BLOCK 0, WARN 0, INFO 1 → CLEAN.
- Size: `browser_worker.py` 567/568 · `_run_start_service.py` 499/500 · `session_runner_gate.py` 277 · `recording_authority.py` 156 · `recording_fetch.py` 414 · `session_binding_resolver.py` 395.
- No per-case names in production code. The `promo` / `outbound` names appear only in tests.
- UI was not touched in Pass 2, so the Pass 1 `check:fe` + vitest result still stands; not rerun.
- Boundary: grant → map → `FetchJob.worker_id` → load `skill_id` → `fetch_session(worker_id)` → vault binding. One identity (the recording owner) flows end to end; traced in test (a).

### Tests run (offline, `--noconftest`, no PG)
- 21 files → **811 passed**, 1 error. The error is `test_recording_scoped_bindings_on_postgres`, which needs `pg_store`. Files: `test_recording_scoped_replay` (10 offline), `test_recording_fetch_screenshot`, `test_recording_fetch`, `test_browser_worker_recording_cutover`, `test_browser_worker_session_fetch_errors`, `test_session_preflight_module_surface`, `test_real_trial_r11_r07`, `test_trial_runner`, `test_dataset_store_coverage`, `test_edge_dispatch_download_table`, `test_live_capabilities`, `test_er2_run_execution_options`, `test_tb_byot_awaiting_login`, `test_replay_screenshot`, `test_skill_types_fetch_extended`, `test_teach_rec_steplist`, `test_test_run_download`, `test_replay_engine`, `test_library_contract_trial`, `test_library_packs_trial_green`, `test_library_versions_no_major_bump`.
- `test_browser_worker_evidence` + `_replay_failloud`: 12 passed / 7 failed. These are the same counts agent E reported before and after; every failure is `AGENTOS_DB_URL` / vault. Their fakes ignore SQL params.
- `test_teach_rec_pb_clock`: 1 failed + 1 error. Both need PG (`pg_store`, `Store()`); the pure `build_run_inputs` clock test passes.

### Not run (PG / EKS — `scripts/test-eks.sh`)
- `test_recording_scoped_replay::test_recording_scoped_bindings_on_postgres`.
- `test_byot_runner_session_resume` (15), `test_d4_workflow_scoped_bindings`, `test_session_relogin_inherit`, `test_browser_recording_preflight`, `test_mcp_person_session`, `test_service_session`, `test_rc6_recording_bind_trial`.
- `test_teach_rec_pb_clock` (PG cases), `test_session_gate_no_dispatch_pg`, `test_dwf_handoff`, `test_recording_lifecycle_v3`, `test_rbac_matrix`.
- T-7 E2E.
