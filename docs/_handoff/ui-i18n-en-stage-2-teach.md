# ui-i18n-en — Stage 2 · area `teach` (T-8)

> Spec `docs/specs/ui-i18n-en.html` · branch `feat/1485-ui-i18n-en` · 2026-10-31 · not committed.
> Done as 5 parallel slices with no shared files (A: teach models + `lib/teach*` · B: `components/teach/Teach*.tsx` + `pages/TeachWorkflow` · C1: `wizard/steps/**` + `pages/TeamCreate` · C2: rest of `wizard/**` · D: `recording/**`, `lib/recording*`, `pages/RecordingStudio*`). The teach agent merged the EN fragments and ran the gates.

## Exit gate (run 2026-10-31, worktree `tmp/wt-1485`)

| Check | Result |
|---|---|
| `node scripts/check-fe-i18n.mjs --area teach` | exit 0 — `ids=1053 en=1053`, failures=0 |
| Literals in the teach file group (gate counting rule) | **1131 → 0** in 87 baseline files (102 files in the group + 9 new `.messages.ts`) |
| `formatjs verify --structural-equality --missing-keys --extra-keys` (extracted vi of the group vs `en/teach.json`) | exit 0, 1053 ids |
| `npx eslint <111 files> --max-warnings=0` | exit 0 |
| `npx tsc --noEmit -p .` | exit 0 (whole tree, at the time of the run) |
| `npx vitest run src/components/{teach,wizard,recording} src/pages/{TeamCreate,TeachWorkflow,RecordingStudio} src/lib/{teach,recording}` | **54 files / 429 tests green** |
| `node scripts/check-fe-tokens.mjs` | OK (0 violations) |
| `node scripts/lint-copy-jargon.mjs <111 files>` | OK |
| Size budgets | no tsx > 300, no ts > 500 (largest: `lib/teachApi.ts` 500, `wizard/steps/Step3BuildTrial.tsx` 290) |

Per file, literals before → after (all after = 0): recording/ExpectationsEditor 7 · ParamSchemaRow 30 · RecordingEditor 20 · RecordingLibraryTable 13 · RecordingParamsPanel 7 · RecordingVersionsPanel 20 · StepEditorTable 20 · StepTeachCells 16 · paramRules 45 · paramSchemaModel 3 · stepEditorModel 1 · teach/TeachActivatePanel 11 · TeachChatPanel 15 · TeachDeviceEffectField 8 · TeachDeviceFixedParams 9 · TeachDeviceRecordBox 13 · TeachDeviceStepCard 9 · TeachDeviceStepsPanel 4 · TeachDeviceTestPanel 20 · TeachDraftPanel 21 · TeachExamPanel 19 · TeachFileDrop 12 · TeachHeldActivation 3 · TeachLessonPanel 9 · TeachMapFoldCard 5 · TeachNotifyRecipients 8 · TeachOwnerPicker 8 · TeachParamSetTable 16 · TeachRecordingDisclosure 1 · TeachRouteConfirm 6 · TeachRulesPanel 8 · TeachRunResultCard 7 · TeachSkillCard 10 · TeachSkillTestTable 8 · TeachStepItem 10 · TeachTestScreenshot 4 · TeachTrialOutput 4 · TeachWiringPanel 11 · teachDeviceModel 2 · teachDraftModel 44 · teachLessonModel 52 · teachLessonReducer 1 · teachOwners 3 · teachParamSetModel 5 · teachPendingModel 19 · teachRulesModel 54 · teachTrialOutputModel 3 · useTeachDeviceSteps 5 · useTeachFormDraft 5 · useTeachSession 11 · wizard/RecordingDatePrompt 17 · RecordingReview 26 · RecordingSetupPanel 12 · RecordingStepsPanel 5 · RecordingStudio 16 · ScheduleControls 7 · WizardFlow 11 · WizardShell 9 · ownerCandidates 1 · schedule 25 · schedule/SchedulePicker 11 · schedule/scheduleModel 15 · steps/CalculationEditorDialog 9 · ClusterCard 19 · DescribeColumnsTable 13 · ExpectedResultUpload 6 · FullValidatePanel 35 · OutputConfigCard 5 · PortalSourceCard 30 · Step2ReadData 28 · Step3BuildTrial 28 · Step4ReviewSchedule 14 · Step5Activated 5 · UnderstandingTable 15 · VerifyClusterCard 18 · lib/recordingApi 20 · recordingStepsApi 5 · teachActivationApi 1 · teachApi 3 · teachErrors 4 · teachLessonApi 2 · teachRunResultApi 6 · pages/RecordingStudio 10 · RecordingStudioEdit 21 · RecordingStudioReview 3 · TeachWorkflow 6 · TeamCreate 25.

**`i18n-ignore` lines left (7, all data sent to / parsed from the server):**
- `components/teach/teachLessonModel.ts:187` — `routeReplyText` "Bước X" goes out as a chat message; the server topic router parses Vietnamese "bước <letter>".
- `components/wizard/schedule.ts` 43–46 (3) — `buildScheduleNL` sentence sent to the engine's `parse_schedule`; 52/55/56 (3) — keywords + regex that parse it back (`scheduleFieldsFromCron`).

## Files changed

- Edited: the 100 non-test files of the group with literals or user-content marks (all files in the group except `teachActivationFollowUp`, `teachDeviceReducer`, `teachFormDraft`, `teachFormReducer`, `teachLiveReducer`, `teachReducer`, `teachReducerHydrate`, `useTeachEvents`, `wizardResume`, `wizardTypes`, `lib/teachEventsApi`, `lib/teachParamSetApi`, `lib/setupTypes`, `lib/useBrowserStream` — those had no copy and are untouched). **`teachReducer.ts` / `teachReducerHydrate.ts` / `wizardResume.ts` untouched (P1.3 INV-1).**
- New (descriptors kept beside the file to stay under budget): `components/teach/{teachDraftModel,teachLessonModel,teachRulesModel,useTeachSession}.messages.ts`, `lib/teachApi.messages.ts`, `components/wizard/RecordingStudio.messages.ts`, `components/wizard/steps/{PortalSourceCard,Step3BuildTrial}.messages.ts`, `components/recording/paramRules.messages.ts`.
- New: `src/i18n/en/teach.json` (1053 ids, sorted).
- Ids: `teach.<screen>.<name>`, `<screen>` = kebab base name of the defining file (`-page` suffix for `pages/*`), so slices could not collide.

## Contracts / shapes

- Label tables consumed as strings keep `Record<k, string>`: `PHASE_COPY`, `SKILL_STATE_COPY`, `STALE_REASON_COPY`, `ROW_OUTCOME_COPY`, `TEST_RESULT_COPY`, `SKILL_KIND_COPY`, `WIRING_SOURCE_COPY`, `EXAM_VERDICT_COPY`, `LESSON_ERROR_COPY`, `PENDING_REASON_COPY` (helper `copyTable()` in `teachLessonModel.messages.ts`: each key is a getter calling `t()`), `PARAM_REASON_LABELS`, `PARAM_TYPE_LABELS` (same getter idea; `pages/WorkflowRun.tsx:28` unchanged). Same pattern as stage-1 `NavItem.label`. **Suggest** the orchestrator lift `copyTable()` into `lib/i18n.ts` if other areas used the same trick (two copies now: teach + paramRules).
- Changed to `MessageDescriptor` (consumers inside the group only, or key-only use): `PENDING_REASON_FALLBACK`, `LESSON_STALE_MESSAGE`, `FREQ_LABELS` (outside use `teachReducerHydrate.ts:102` checks keys only), `KIND_LABELS`, `WEEKDAY_LABELS`, `WIZARD_STEPS`, `RELATIVE_PRESETS[].message`, `MODE_LABELS`, `RECORDING_STATUS_LABELS {message, cls}`, `STEP_ACTION_LABELS`, `NOISE_REASON_LABELS`.
- All exported copy functions still return `string` (`describeSchedule`, `formatFiring`, `activatedScheduleSummary`, `nextRunsPreview`, `relativeLabel`, `stepActionLabel`, `recordingStatusLabel`, `recordingErrorMessage` — its `fallback` param is now optional instead of a Vietnamese default, `chatFailedMessage`…).
- `NO_PERMISSION_MESSAGE` → `noPermissionMessage()` in `lib/teachErrors.ts`, `lib/recordingApi.ts`.
- `toLocale*` → `fmtNumber` in `teachPendingModel.ts`, `teachLessonModel.ts` (`cellText`, `matchPctText`), `TeachSkillTestTable.tsx`. **No format helper missing.**
- `data-i18n="user-content"`: chat turns + server questions/chips/tool notes, draft summary, rules, notes, step/skill names, file previews, sample/preview cells, column names, mismatch keys/values, file/recording/workflow names, server step descriptions, "recorded by" cells.

## Tests changed (types only, same strength)

- `components/teach/teachPendingModel.test.tsx`, `components/teach/teachLessonReducer.test.ts`: `PENDING_REASON_FALLBACK` / `LESSON_STALE_MESSAGE` are descriptors ⇒ compare `t(CONST)`. No other test touched.

## Behaviour notes for the reviewer

- Counts now use ICU plural (`{n, plural, other {# bước}}` in vi). Vietnamese text unchanged for normal numbers; in slice B, counts ≥ 1,000 now get a thousands separator (slice D passes validation limits as `String()` to stay byte-identical).
- Strings built by concatenation became whole messages or two variants (recording hint form/download, "Khớp" with/without key columns, "Lưu lúc" with/without user, portal fetch-failure reteach/retry). Wrapped JSX text was collapsed to one space as it rendered before.
- Developer-only `Error` texts in `lib/teachApi.ts`, `lib/teachLessonApi.ts` switched to English (not user-visible: `formatApiError` shows the fallback for non-`ApiError`).
- Local variables named `t` renamed (`text`, `delta`, `minted` …) so they don't shadow `t()`.
- Two pre-existing "trợ lý" strings (`teach.describe-columns-table.intro`, `teach.step3-build-trial.fix-intro`) became single-line literals and now trip `lint-copy-jargon`; kept byte-identical (R-7) with `// lint-copy-jargon-ignore` + reason. **Copy owner should reword** (P4 R-1); EN says "assistant".
- Persona name kept as **"Tím"** in EN (`teach.lesson-model.wiring.tim`, `teach.wiring-panel.suggest`) — the only diacritics in `en/teach.json`. If the T-11 EN lane bans Vietnamese letters, decide "Tim" vs allow-list.

## EN terms chosen that are not in the glossary

| vi | en |
|---|---|
| chạy thử | trial (noun) / Test (button) · "Chạy thử bước này" → Test this step |
| Chạy kiểm tra | Check |
| bài dạy / bài thi (cuối) | lesson / (final) exam |
| bản ghi, ghi thao tác | recording, record actions |
| bước lặp | repeating step |
| nối các bước | connect(ing) the steps |
| khoá / mở khoá | lock / unlock |
| Đúng rồi | That’s right |
| file mẫu / dòng mẫu / dữ liệu mẫu | sample file / sample rows / sample data |
| đối soát · chuẩn hoá · phát hành · gộp | reconcile · normalise · publish · merge |
| tham số (cố định / động / có kiểu) | (fixed / dynamic / typed) parameters |
| Hỏi lúc chạy · Nhập khi chạy · Form chạy | Ask at shift time · Entered at start · start form |
| lần chạy kế tiếp · lượt chạy | upcoming shifts · shift |
| cột kết quả · cách tính · nguồn dữ liệu | result column · calculation · data source |
| kết quả mong đợi · Kỳ vọng · ngưỡng sai số · lệch | expected result · Expectations · tolerance · difference |
| Dạy lại thao tác · Dạy portal · cổng | Re-teach the recording · Teach a portal · portal |
| phiên đăng nhập · mốc đăng nhập · Hết pha đăng nhập | sign-in session · login marker · End of login |
| Dấu nhận biết · nhiễu · bước gửi / Điểm gửi · Mốc ngày · mốc tương đối | Identifier · noise · submit step / Submit point · Date anchor · relative anchor |
| Lũy kế đầu tháng/tuần | Month-to-date / Week-to-date |
| Loại thao tác · Chỉ đọc / Ghi · Nhạy cảm · Đang dùng | Action type · Read only / Write · Sensitive · In use |
| Bản nháp đang dở · Người phụ trách | Drafts in progress · Owner |
| Theo danh sách (lặp) | From a list (repeat) |

Small inconsistency to settle in T-11 review: "bản ghi" is "recording" everywhere, but "chạy thử" is "trial" (noun) in models/recording and "test" in buttons/wizard.

## Out of scope (seen, not touched)

- `components/workflows/WorkflowNotifyRecipientsEditor.tsx:32` (work area) passes a hard-coded Vietnamese `saveNote` to `TeachNotifyRecipients`.
- `pages/RecordingStudioEdit.tsx` shows the raw API `status` in a badge (pre-existing); could use `recordingStatusLabel()` — not a copy change, left alone.
- During the run, `tsc` showed 4 transient errors in `lib/coworkDownload.ts` (work area, MSG used before declaration); the final whole-tree `tsc` was clean.
