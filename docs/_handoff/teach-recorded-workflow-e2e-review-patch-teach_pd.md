# teach-recorded-workflow-e2e — review patch · teach_pd (Portal + Cowork)

> Agent `teach_pd` · 2026-10-22 · Area: every UI-* finding (rev_ui.md) and every CW-* finding (rev_cowork.md).
> UI-1's server side belongs to PC. It is now in the tree: a durable per-run log, `Last-Event-ID: 0` or no header replays the retained log, and ids are the per-run `seq`. The client below matches that.
> Nothing is committed and nothing was deployed. No kind work.

## Finding → fix → test → status

| ID | Sev | Fix (root, generic tier) | Test (red when reverted: checked by putting the HEAD file back) | Status |
|---|---|---|---|---|
| UI-1 | P1 | **Client side.** The run reducer now dedupes by `seq` only *within one connection*. `startRunEpoch` resets `lastSeq` every time `subscribeSse` reports `open`, while the state already built is kept. A lower id on a new connection (another pod, an API restart) is applied. Every fold sets state, so a replay is idempotent. Resume still sends the last seen id (`lib/sse.ts`). Files: `components/runs/runLiveModel.ts`, `useRunLive.ts`. | `runLiveModel.test.ts` "UI-1: kết nối mới … id NHỎ hơn ⇒ frame vẫn được áp"; `useRunLive.test.tsx` "UI-1: nối lại (kỳ mới)…" (red on revert: 2/6 and 2/2) | ✅ |
| UI-2 | P1 | **Portal and Cowork.** On open or F5, the first connection reads the run stream from the start (`RUN_STREAM_FROM_START = "0"`). With PC's durable log, that replay *is* the run's read model, so an `awaiting_login` published before the page opened rebuilds the "Tôi đã đăng nhập" card in the same reducer. Cowork `useRunLive` follows with `lastEventId: "0"`. | `useRunLive.test.tsx` "UI-2: mở trang / F5 ⇒ … Last-Event-ID 0 …"; Cowork `liveViews.test.tsx` now expects `runsSubscribe("run_1","0")` | ✅ (depends on PC's durable replay. With the old in-memory bus, "0" still replays the pod buffer.) |
| UI-3 | P2 | **Post-activation editors added** on the workflow information page `/workflows/:id/detail` (`ActivatedWorkflowDetail.tsx`, shown with `workflow.edit`). (a) `WorkflowParamSetsEditor` reuses `TeachParamSetTable` and `teachParamSetModel`, with one table for both hosts. Its route is `GET/PUT /workflows/{wf}/param-sets/{step}` per workflow step (404 ⇒ hidden). Existing rows **keep `row_key`**, so their isolated profile stays stable. (b) `WorkflowNotifyRecipientsEditor` reuses `TeachNotifyRecipients` per notify step and calls `PUT …/notify-recipients`. Pure helpers are in `components/workflows/workflowSettingsModel.ts`. The shared presentational components gained optional copy props (`note`, `saveNote`, `idBase`). Both guides (VN + EN) now name the real page and cards. **Gap:** columns come from the existing rows' value keys, typed by value, because `WorkflowParamSet` carries no param schema. The server still validates (`param_invalid`). See REQUEST 2. | `components/workflows/workflowSettings.test.tsx` (3 tests: row_key kept on save, only steps with a list shown, recipients PUT with the full list) | ✅ (typed columns: REQUEST 2) |
| UI-4 / NE-6 | P2 | A live `chat_turn` that would add a new turn or card from the other door is no longer rendered from the redacted payload. It bumps `reloadNonce`, so `GET /teach/{id}` brings back the unredacted history through `HYDRATE`. A known turn changes nothing. This door's own pending turn still just gets its `turn_id`. File: `teachLiveReducer.ts`. | `teachLiveReducer.test.ts` (2 cases rewritten); `useTeachSessionLive.test.tsx` checks the reloaded unredacted text replaces the masked payload | ✅ |
| UI-5 | P2 | **Not fixed (blocked on BE + contract).** `ActivateBody` (pydantic, extras ignored) does not check a version. Also, `formDraft.flush` PATCHes just before activating, so the client does not know the post-flush `draft_version` and cannot send a correct one. A client-only change would be decoration. See REQUEST 1. | — | ❌ REQUEST 1 |
| UI-6 | P2 | Save is disabled unless the selected tenant's policy loaded (`policyQ.isSuccess`). The textarea is disabled until then and is no longer reset to `""` while loading. File: `NotifyRecipientDomainsPanel.tsx`. | `NotifyRecipientDomains.test.tsx` "không lưu được khi … tải lỗi (review UI-6)" | ✅ |
| UI-7 | P3 | `useTeachEvents` wires `onClosed` → `LIVE_CLOSED{reason}` → `sync.closed`. `TeachWorkflow.tsx` shows "Đã ngắt đồng bộ với Cowork … tải lại trang". | `useTeachSessionLive.test.tsx` "stream dừng hẳn … (review UI-7)"; reducer test | ✅ |
| UI-8 | P3 | `run.login_resolved` closes only the step named by `data.step_id`, and closes every box when no step is named (today's payload). Done in Portal `runLiveModel.ts` and Cowork `runLive.ts`. **The server payload has no `step_id` yet**, see REQUEST 3. | Portal `runLiveModel.test.ts` "UI-8 …"; Cowork `runLive.test.ts` "run.login_resolved naming a step closes only that step's box" | 🟡 client ✅, server REQUEST 3 |
| UI-9 | P3 | `downloadUrl` matches the artifact **only** by `path === object_key`. The name fallback is removed, and a no-match throws `artifact_not_found`. `object_key` exposure in `RunSummary.artifacts` is server-side: REQUEST 4. | `lib/teachRunResultApi.test.ts` (2 tests; red on revert) | 🟡 client ✅, server REQUEST 4 |
| UI-10 | P3 | The download tab opens synchronously in the click (`window.open("about:blank")`, `opener = null`) and gets the presigned URL when it arrives. On error the tab closes and the error shows. File: `TeachRunResultCard.tsx`. | `teachRecordedCards.test.tsx` (tab opened before the API answers; error closes the tab) | ✅ |
| UI-11 | P3 | One renderer: `components/runs/RunSummaryNumbers.tsx` (verified narrative only, held note, counts `vi-VN`, rules). `RunSummaryCard` and `TeachRunResultCard` both use it. | `RunSummaryCard.test.tsx`, `teachRecordedCards.test.tsx` (copy aligned) | ✅ |
| UI-12 | P3 | Both guides (VN line ~1265 too, same wrong path) now cite `/recording-studio/:skillId`. | grep: 0 hits of `/builder/agents/:agentId/recording-studio` | ✅ |
| UI-13 | P3 | `WorkflowRun.tsx` file-input branch re-indented (whitespace only). | tsc/eslint | ✅ |
| UI-14 | P3 | The `SchedulePicker` preview query keys on `useDebouncedValue(value.cron)`, reusing the existing `lib/kbDebounce.ts` (300 ms). | `SchedulePicker.test.tsx` "đổi lịch liên tiếp ⇒ chỉ xem trước giá trị cuối" (red on revert) | ✅ |
| CW-1 | P1 | `useTeachLive.send` runs the turn through the canonical `liveStream.followOnce`: listeners attached before `teachSend`, chunks that beat the handle queued, text buffered across chunks (the old per-chunk parse also broke frames split across chunks). The second global `onStreamChunk` path is removed. Shared frame reading is in `teach.ts::teachFrameOf`. `busy` resets on end, error and send failure. | `liveViews.test.tsx` "keeps Tím's whole answer when the reply streams back before the send handle" (chunks split mid-frame + end before the handle; red on revert) | ✅ |
| CW-2 | P2 | New `ProfileSlot::Unidentified`. It is never served and never evicts Default. `slot_of`: an unknown dir or a non-key dir ⇒ Unidentified (only *no flag* ⇒ Default). The relay hello now says `launcher_read` (`launcher_user_data_dir() -> Result<Option<PathBuf>, &str>`: `ps` or `/proc` failure ⇒ Err). `profiles::hello_slot` treats `launcher_read != true` (failed or an old build) as Unidentified. A hello timeout is **refused** (`hello_timeout`), not served as Default. bridge.rs non-test LOC 497 (unchanged). | `bridge.rs` `a_connection_the_host_cannot_place_never_takes_the_default_slot`, `a_connection_that_never_says_hello_is_refused_not_served_as_default`; `profiles_tests.rs` `…the_default_or_nowhere`, `a_hello_that_could_not_read_its_browser_is_never_the_default_profile` (all red on revert) | ✅ |
| CW-3 | P2 | Outside my file list (`.dockerignore` / `infra/docker/api.Dockerfile`). | — | ❌ REQUEST 5 |
| CW-4 | P2 | **Host side.** `test_replay::run` refuses up front an account check with `step_seq >= stop_before_seq` (`account_check_unreachable:<seq>`, failed), uploads the refusal report, and the browser is never told. The extension is unchanged (outside my files); the host is the one gate in front of it. | `job_kinds_tests.rs` `an_account_check_past_the_stop_is_refused_not_skipped` (red on revert) | ✅ (server-side refusal at bind time optional: REQUEST 6) |
| CW-5 | P3 | Doc comments fixed in `profiles.rs` and `job_kinds.rs`: `profile_missing` is reported **degraded** (S1-D §1). | — (comment) | ✅ |
| CW-6 | P3 | Outside my file list (`apps/cowork-extension/src/probe.ts`). | — | ❌ REQUEST 7 |
| CW-7 | P3 | `kind_refusal` (host per-kind ceiling, after the enforcer allowed) now calls `leave_refusal_report`. For enforcer Deny/Ask the doc is narrowed instead: the runtime's "decide, then act — nothing touches the network before the enforcer allows" invariant wins, and the server reads a missing report (`missing_ok`). The `test_replay.rs` module doc says so. | `job_kinds_tests.rs` `a_test_the_host_refuses_for_its_level_still_leaves_its_report` (red on revert) | ✅ |
| CW-8 | P3 | `ProfileStore::ensure` creates with `DirBuilder::mode(0o700)` (no umask window), then refuses a root or profile that is a symlink (`symlink_metadata`) before chmod. | `profiles_tests.rs` `a_symlink_in_place_of_a_profile_is_refused_not_followed` | ✅ |
| CW-9 | P3 | `CoworkApp.tsx`: `teachOpenTake()` failure ⇒ `setLinkError(…)` (no swallow). | `ui/coworkAppLinks.test.tsx` | ✅ |
| CW-10 | P3 (design note) | **No change, by decision.** Spec R-4 and mcp-enablement R-13 say a `submits` marker is *not* a commit (search buttons carry it). Refusing `submits:true` without a stop would refuse legitimate read-only tests. The guarantee stays the server's `stop_before_seq` (NULL `effect` counts as write). | — | ⏸ recorded |

## Files changed (my area only)
Portal `services/ui-v2/src`:
- `components/runs/{runLiveModel.ts, useRunLive.ts, RunSummaryCard.tsx, RunSummaryNumbers.tsx (new), runLiveModel.test.ts, useRunLive.test.tsx (new), RunSummaryCard.test.tsx}`
- `components/teach/{teachLiveReducer.ts, useTeachEvents.ts, teachParamSetModel.ts, TeachParamSetTable.tsx, TeachNotifyRecipients.tsx, TeachRunResultCard.tsx, teachLiveReducer.test.ts, useTeachSessionLive.test.tsx, teachRecordedCards.test.tsx}`
- `components/workflows/{WorkflowParamSetsEditor.tsx, WorkflowNotifyRecipientsEditor.tsx, workflowSettingsModel.ts, workflowSettings.test.tsx}` (all new)
- `components/admin/{NotifyRecipientDomainsPanel.tsx, NotifyRecipientDomains.test.tsx}`
- `components/wizard/schedule/{SchedulePicker.tsx, SchedulePicker.test.tsx}`
- `lib/{teachRunResultApi.ts, teachRunResultApi.test.ts (new)}`
- `pages/{ActivatedWorkflowDetail.tsx, ActivatedWorkflowDetail.nav.test.tsx, TeachWorkflow.tsx, WorkflowRun.tsx}`

Cowork `apps/cowork`:
- `src/{runLive.ts, runLive.test.ts, teach.ts}`
- `src/ui/{useRunLive.ts, useTeachLive.ts, CoworkApp.tsx, liveViews.test.tsx, coworkAppLinks.test.tsx (new)}`
- `src-tauri/src/{bridge.rs, profiles.rs, profiles_tests.rs, job_kinds.rs, job_kinds_tests.rs, test_replay.rs}`

Docs: `docs/guide/user-guide.html`, `docs/guide/agentops-user-guide.html` (UI-3 post-activation editors, UI-12 route).

## Contracts / shapes
- Run stream (consumer side): the first connection sends `Last-Event-ID: 0`, a reconnect sends the last seen id, and dedupe applies only within one connection. This matches PC's `resume_point` (absent/0 ⇒ whole retained log).
- Relay → host `bridge.hello` gains `launcher_read: bool` (host-internal, same binary, not a contract file). Absent ⇒ Unidentified (fail-closed).
- `replay_test` new failure code `account_check_unreachable:<seq>` (failed, report uploaded with `fail_reason`).
- No `contracts/**` edits. `TeachParamSetRowDraft` gains optional `rowKey` (FE-internal).

## Gates (real numbers)
- `services/ui-v2`: `npm run check:fe` exit 0 (eslint + tsc + e2e tsc); `npm run test` **135 files / 1171 tests passed**.
- `apps/cowork`: `npx vitest run` **21 files / 180 passed**; `npm run build` (typecheck + vite) ok.
- `apps/cowork/src-tauri`: `cargo fmt` clean; `cargo test` **389 lib + 19 + 8 integration passed**; `cargo clippy --all-targets -- -D warnings` clean.
- Size: every changed `.tsx` ≤ 300 (largest `TeachWorkflow.tsx` 151); Rust non-test LOC bridge 497, profiles 394, job_kinds 437, test_replay 371 (≤ 500); `job_kinds_tests.rs` 755 ≤ 800.
- Red-when-reverted: run for every fix with a test (HEAD file restored, test re-run, then put back).

## Tech freshness
No new dependency (npm or crate). `std::os::unix::fs::DirBuilderExt::mode` and `fs::symlink_metadata` are std (stable). Context7 not needed (no third-party API used).

## Debt for the ledger (orchestrator writes)
- P3: `TeachParamSetTable` columns post-activation are value-typed until REQUEST 2 lands (no date picker for date params on the workflow page).
- P3: `lib/kbDebounce.ts::useDebouncedValue` is now a generic hook used outside KB. Rename/move to `lib/useDebouncedValue.ts` in a batch.

## REQUESTS TO OTHER OWNERS
1. **PB/PC + contracts (UI-5):** `POST /teach/{id}/activate` should accept optional `draft_version` and answer `409 draft_version_stale` on mismatch. `PATCH /teach/{id}/draft` should return the new `draft_version` so `formDraft.flush` can hand it on. Update OpenAPI `TeachActivate` and regenerate. The Portal then sends `draft_version` from flush on activate and maps the 409 to `LIVE_DRAFT_STALE` (existing `isDraftVersionStale` path): a 5-line change in `useTeachSession.ts` + `teachApi.ts`.
2. **PB + contracts (UI-3):** `GET /workflows/{wf}/param-sets/{step}` should also return the body recording's `iterate` params (`RecordingParam[]`, same `recording_params.normalize_schema`). The post-activation table then gets typed columns (date/enum), and `paramSetColumns` uses them when present.
3. **PB (UI-8):** `session_resume.resolve_login_wait` should put `step_id` in the `run.login_resolved` payload (`on_login_resolved` knows it). Both clients already close only that step's box when it is present.
4. **PC/PB + contracts (UI-9):** `RunSummary.artifacts[]` should carry `artifact_id` (and stop exposing the MinIO `object_key` to the browser); the client will then call `/artifacts/{id}/download-url` directly.
5. **Infra owner (CW-3):** add `scripts/e2e/` to the repo-root `.dockerignore` (or narrow `COPY scripts` in `infra/docker/api.Dockerfile`).
6. **PE (CW-4, optional defence in depth):** the server could also refuse binding an account check at or after the commit point when building the `replay_test` payload (`replay_test.py`). The host now refuses it either way.
7. **Extension owner (CW-6):** `apps/cowork-extension/src/probe.ts` should `chrome.tabs.remove(tabId)` in `catch` when the tab was created.
