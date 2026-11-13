# teach-recorded-workflow-e2e — Stage 2 · S2-I1 (T-9 part 1: Portal "Dạy việc")

Owner: KhoiPD@fpt.com · 2026-10-22 · agent `teach_s2i1` · status: **DONE (code + unit tests; E2E = T-11)** · nothing committed

## 0. Harness location (§13.1)
Orchestration/Observability (R-1 live sync, R-16 card), Validation/Governance (R-6 test replay, R-10 activation gate, R-15 L3 recipients), Context (R-5/R-7 typed param-set rows). FE only, `services/ui-v2`. Templates followed: `teachDeviceReducer.ts` (sub-reducer delegated by `teachReducer`), `useTeachDeviceSteps.ts` (hook = dispatch + TanStack Query), `lib/deviceStepApi.ts` (typed client over `lib/http.ts::call`).

## 1. Scope (✅ = code + unit test + wired in the Portal page; real E2E = T-11)

| Req | Deliverable | Status |
|---|---|---|
| R-1 / D-13 | `GET /teach/{id}/events` → `lib/teachEventsApi.ts` (parse + `subscribeSse`, Last-Event-ID resume) → `useTeachEvents` → ONE action `LIVE_EVENT` → `teachLiveReducer` (chat_turn dedup turn_id+role, own in-flight turn not duplicated; draft_patch newer ⇒ reload; recording.saved ⇒ reload draft + recordings + trialStale; test_replay.* ⇒ per-step pointer). Writes: `useTeachSession.patchDraft(body)` sends `draft_version`; 409 `draft_version_stale` ⇒ `LIVE_DRAFT_STALE` ⇒ reload. INV-1 grep test (`teachInv1.test.ts`): only 4 UI-only `useState`s allowed by name. | ✅ |
| R-3/R-4/R-5 (teach host) | `TeachDeviceStepCard` split (167 → 143 LOC + `TeachDeviceRecordBox`, `TeachDeviceFixedParams`, `TeachRecordingDisclosure`, `TeachOwnerPicker` moved out of the activate panel); embeds S2-I2's ONE `RecordingEditor host="teach"` lazily (mounted only when the disclosure opens); "Loại thao tác" stays above "Chạy thử" (TD-0931); `onVersionChange` ⇒ `recordingChanged` (reload + trial stale). | ✅ |
| R-6 | "Chạy thử bước này" → `POST /devices/test-replays` (`lib/deviceTestReplayApi.ts`), pointer in reducer, detail `GET …/{id}` polled while `pending` (event-driven refetch via query key on verdict); PASS ✅ + ≤5 preview rows; FAIL "lỗi ở bước số N của bản ghi" + reason label + step error + screenshot indicator + diff (missing columns by name, file kind, row count, account); `stale` badge from server; write step explains it stops before submit. | ✅ (screenshot is an indicator, not a link — REQUEST R1) |
| R-7 / R-20 | Map body detection from draft graph (`node.type === "map"`, `data.body`) → `DeviceStepView.mapStepId`; `TeachParamSetTable` (typed cells per `iterate` param, label, login_policy fresh/shared, problems listed) in `state.form.paramSets`; test replay uses row 1 as `sample`. Persisted by `PUT /workflows/{wf}/param-sets/{map}` right after activation. | ✅ |
| R-10 | `teachDraftModel.deviceEvidenceProblem` in `activationReadiness`: every device card needs trial row `device_evidence.status === "pass"`; missing/absent ⇒ "Bước “…” chưa chạy thử…", stale ⇒ "…đã đổi sau lần chạy thử…" (fail-closed). A live passing test marks the workflow trial stale. R-5 MCP gate stays server-side (422 text shown). | ✅ |
| R-12 | `TeachActivatePanel` embeds S2-I2's `SchedulePicker` (cron + tz) — `state.form.schedule`; reducer rule `syncedScheduleForm` keeps it in step with the wizard's `scheduleFreq/Time` both ways; hydrate reads a stored cron (or derives one from the NL string); activation sends `schedule: cron`. | ✅ (timezone not sent — S2-I2 REQUEST R4) |
| R-15 | `TeachNotifyRecipients` in the activate panel (`state.form.notifyExtras`, default owner implicit, L3 approval explained); after activation `GET` then `PUT /workflows/{wf}/notify-recipients` per notify step (`lib/notifyRecipientsApi.ts`). | ✅ |
| R-14 | `TeachRunResultCard` in `TeachChatPanel` for `run_result` turns (card on the live event, or `turn_id run_result:<run>:…` after reload) — source of truth `GET /runs/{id}/summary`; numbers table always, narrative only when `verified`, held note, per-artifact download via `/runs/{id}/artifacts` → `/artifacts/{id}/download-url` (owner-checked presign), link "Xem lượt chạy". `lib/teachRunResultApi.ts` is also used by S2-I2's `RunSummaryCard`. | ✅ |
| Guides | VN `docs/guide/user-guide.html` (`#teach-step-list`, `#teach-param-set`, `#teach-test-replay`, `#teach-live-sync`, `#teach-activate-recorded`, `#teach-run-result`, `#templates-typed-form`, `#run-live`, Studio "một trình sửa, hai nơi" callout, TOC) + EN `agentops-user-guide.html` (`#s3-step-list`, `#s3-param-set`, `#s3-test-replay`, `#s3-live-sync`, `#s3-activate-recorded`, `#s3-run-result`, `#s5-live`, `#s5-typed-form`) — covers S2-I2's screens (R6 copy). | ✅ |

## 2. Files
- New: `components/teach/{teachLiveReducer,useTeachEvents,teachParamSetModel,teachActivationFollowUp}.ts`, `components/teach/{TeachDeviceTestPanel,TeachParamSetTable,TeachNotifyRecipients,TeachRunResultCard,TeachDeviceRecordBox,TeachDeviceFixedParams,TeachRecordingDisclosure,TeachOwnerPicker}.tsx`, `lib/{teachEventsApi,teachParamSetApi,teachRunResultApi,deviceTestReplayApi,notifyRecipientsApi}.ts`.
- Changed: `components/teach/{teachReducer (497 LOC),teachReducerHydrate,teachDeviceReducer,teachDeviceModel,teachDraftModel,useTeachSession,useTeachDeviceSteps,TeachDeviceStepCard,TeachDeviceStepsPanel,TeachActivatePanel (151),TeachChatPanel}.ts(x)`, `lib/teachApi.ts` (types `card`, `device_evidence`, `draft_version`, `last_event_seq`, map node `data`; `patchDraft(…, draftVersion)`, `isDraftVersionStale`), guides.
- Tests new: `teachLiveReducer.test.ts` (11), `teachInv1.test.ts` (2), `teachDeviceGate.test.ts` (5), `teachParamSet.test.tsx` (5), `teachRecordedCards.test.tsx` (6), `teachScheduleSync.test.ts` (3), `useTeachSessionLive.test.tsx` (5), `lib/teachEventsApi.test.ts` (4); edited: `useTeachDeviceSteps.test.tsx` (+2), `TeachActivatePanel.test.tsx` (+3, schedule radio/cron, QueryClient wrapper), `teachDeviceSteps.test.tsx` (QueryClient wrapper, new action stubs), `useTeachSession.test.tsx` (mock events).
- Every `.tsx` ≤ 300 (largest `TeachDraftPanel` 213); `.ts` ≤ 500 (`teachReducer` 497).

## 3. Contracts (both sides read)
`/teach/{id}/events` frame `{seq,kind,at,door,payload}` (S1-F) · `POST/GET /devices/test-replays` = `DeviceTestReplay*` · `GET/PUT /workflows/{wf}/param-sets/{step}` = `WorkflowParamSet*` (404 ⇒ null) · `GET/PUT /workflows/{wf}/notify-recipients` = `NotifyRecipient*` (PUT = full extra list per step) · `GET /runs/{id}/summary` = `RunSummary` · trial row `device_evidence {status, test_replay_id?}` (S1-D) · PATCH `/v2/setup/teach/{id}` `draft_version` → 409 `draft_version_stale`.

## 4. Tests (real numbers)
- Baseline clean HEAD `2d04f15` (before any change, same worktree): vitest 77 files / 689 passed, 0 failed ⇒ no pre-existing reds.
- Final (shared worktree incl. S2-I2): `npm run check:fe` **exit 0** (eslint, fe-tokens OK, tsc, e2e tsc); `npm run test` **96 files / 786 passed, 0 failed**. `components/teach` + teach libs: 17 files / 163 tests.
- Mutations (reverted): remove device gate ⇒ red; drop `seq ≤ lastSeq` guard ⇒ red; drop chat dedup ⇒ red.
- `scripts/secret-scan.sh` on my paths: CLEAN. Context7 `/tanstack/query`: `refetchInterval(query)` + `placeholderData` current v5 API; no new dependency.

## 5. Decisions (for §D-19)
- AD-S2I1-1 Events stream opens once per mount from seq 0 after the first HYDRATE: old events only rebuild the "latest test replay per step" pointer (no list route, REQUEST R2); chat/draft events ≤ hydrated seq are ignored.
- AD-S2I1-2 A live passing test replay or `recording.saved` marks the workflow trial stale (new evidence ⇒ trial must re-run to count it).
- AD-S2I1-3 Param-set rows live in `state.form.paramSets` until activation (no workflow id yet), then PUT; NOT durable across F5 before activation (debt D-1).
- AD-S2I1-4 Recipients PUT after activation (stage-1-done §7 item 2) so the first version pin gates extras as L3; failure keeps the user on the page with the named missing part (activation not rolled back).
- AD-S2I1-5 Schedule: `form.schedule` (cron+tz) is the activation value; the wizard's freq/time stay in sync through one reducer rule.
- AD-S2I1-6 Test sample for a loop step = row 1's typed values (D-9).

## 6. REQUESTS TO OTHER OWNERS
- R1 (backend): `GET /devices/test-replays/{id}/screenshot` (owner-checked presign) — FE shows only "Đã chụp màn hình" today.
- R2 (backend): `GET /devices/test-replays?teach_session_id=` (latest per step) — would replace the replay-from-0 rebuild.
- R3 (S2-I2 / page owner `pages/TeachWorkflow.tsx`): pass `hasNotifyStep={draftNotifyStepIds(state.draft).length > 0}` (from `components/teach/teachActivationFollowUp`) to `TeachActivatePanel` (today recipients show always).
- R4 (S2-I2 / `components/wizard/WizardFlow.tsx`): replace `api.patchDraft(...)` with `teach.patchDraft(...)` so wizard writes carry `draft_version` and a 409 reloads instead of overwriting (D-13).
- R5 (S2-I2 R4, backend): activation `timezone`.

## 7. Debt (orchestrator: ledger)
| # | Sev | Area | Description | Fix |
|---|---|---|---|---|
| D-1 | P2 | ui | param-set rows + notify extras before activation are not durable (F5 loses them) | allow `form_draft.param_sets/notify_extras` keys or a session-scoped param-set route |
| D-2 | P3 | ui | activation gate does not block an empty/invalid param set (needs schema in the page) | server-side check at activate (map with 0 rows) |
| D-3 | P3 | ui | `teachReducer.ts` at 497/500 LOC | move form/build cases into a `teachFormReducer` sub-reducer |
| D-4 | P3 | ui | `teachApi.ts` 432 LOC | split types into `teachTypes.ts` |
