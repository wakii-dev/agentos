# teach-recorded-workflow-e2e — Stage 2 · S2-I2 (T-9 part 2: recording editor, typed run form, schedule, live run view)

Owner: KhoiPD@fpt.com · 2026-10-22 · agent `teach_s2i2` · status: **DONE (code + unit tests; E2E = T-11)** · nothing committed

## 0. Component API for S2-I1 (embed in the teach card / TeachActivatePanel)

```tsx
// ONE recording editor (steps + typed params + expectations) — R-3 / R-4 / R-5.
import { RecordingEditor } from "@/components/recording/RecordingEditor";
<RecordingEditor
  recordingId={rec}                 // provisional (skill_id NULL) or library recording — keyed by id only
  host="teach"                      // optional, "studio" | "teach" (copy only; routes/behaviour identical)
  onVersionChange={(saved) => …}    // optional; after PUT /recordings/{id}/steps minted a new version:
                                    // saved = {recording_id, version, parent_recording_id, effect, submit_seq,
                                    // teach_steps_rebound, upgrade_proposals, status:"draft"}. The editor follows
                                    // saved.recording_id itself; dispatch it into teachReducer (the server also
                                    // emits `recording.saved` on /teach/{id}/events).
  readOnly={false}                  // optional
/>

// Schedule (R-12): cron + timezone, preview of next firings with resolved relative dates, overlap note.
import { SchedulePicker } from "@/components/wizard/schedule/SchedulePicker";
import { type ScheduleValue, DEFAULT_SCHEDULE, describeSchedule } from "@/components/wizard/schedule/scheduleModel";
<SchedulePicker
  value={value}                     // ScheduleValue = { cron: string; timezone: string } — keep it in teachReducer.form
  onChange={(next) => dispatch(…)}  // FULLY controlled, no internal draft state (INV-1)
  workflowId={wfId}                 // optional: preview route is per workflow ⇒ absent = description + "có sau khi kích hoạt"
  defaultInputs={{ date_from: { relative: "M-1:SOM" } }}  // optional: relative descriptors to preview
  idPrefix="teach-schedule"         // optional (unique ids when two pickers on one page)
/>
// Activation: send `schedule: value.cron` — parse_schedule accepts an explicit 5-field cron verbatim.
```

Libs: `lib/recordingStepsApi.ts` (`recordingStepsApi.getSteps/putSteps/getParams/putParams`, types
`RecordingStepsView`, `RecordingStepListSaved`, `RecordingParam`, `RecordingParamSchema`, `RecordingParamsView`,
`RecordingExpectations`, `codedFieldErrors(error)`), `lib/deviceProbesApi.ts` (`create`, `openLogin`, `retryJob`,
`probeForWait`), `lib/sse.ts` (`SseEvent.id`, `SseStreamOptions.headers`, new `subscribeSse` with Last-Event-ID
reconnect + backoff/jitter). Value checks: `components/recording/paramRules.ts::checkParamValue` (the ONE client mirror
of the server validator).

## 1. Scope (✅ = code + test + wired; E2E through kind is T-11)

| Req | Deliverable | Status |
|---|---|---|
| R-3 | `StepEditorTable` = ONE editor, two hosts (`host` prop, default `studio` ⇒ Studio page unchanged); teach host: delete / reorder / deterministic noise hints ("Bỏ N bước có vẻ là nhiễu"), sign-in boundary row, save via `PUT /recordings/{id}/steps` keeping ORIGINAL `seq`, follows the new version id; `recording_invalid` rendered with its server message ("Bản ghi không hợp lệ (recording_invalid): …") | ✅ (`RecordingEditor`, `StepTeachCells`, `stepEditorModel` teach section) |
| R-4 | per-step effect `Chỉ đọc / Ghi-gửi`, explicit submit toggle (`submits`), "Điểm gửi" marker from `submit_seq`; a `read` recording's steps are pre-filled `effect: read` so a save never silently tightens it (stage-1 merge debt P3) | ✅ |
| R-5 | typed param schema editor (`GET/PUT /recordings/{id}/params`): mark a step value/URL as param (`bind {step_seq: original seq, field}`), type text/number/integer/date/datetime/enum/boolean, format (server whitelist), enum values, required, mode fixed/runtime/relative/iterate, relative presets (Q2 `M-1:SOM`/`M-1:EOM`), min/max, account `check {step_seq, op}`; expectations `{file_kind, required_columns, row_range, account_check}`; client `schemaIssues` + server `422 param_invalid{key,reason}` per row | ✅ (`RecordingParamsPanel`, `ParamSchemaRow`, `ExpectationsEditor`, `paramSchemaModel`, `paramRules`) |
| R-5 | `WorkflowRun.tsx`: fields from the typed schema (date / datetime-local pickers, number with min/max, enum select, boolean switch), client validation mirroring the server, typed payload (numbers/booleans/ISO dates; empty relative-default field omitted so the server resolves it), server `422 param_invalid{key,reason}` shown on the field; **date-guessing-by-name removed** (`isDateInput` deleted; test pins a `date_from` of type string rendering as text) | ✅ (`components/runs/TypedRunField`, `runFormModel`) |
| R-12 | `components/wizard/schedule/SchedulePicker` + `scheduleModel`: cron + timezone (daily / weekly / monthly / raw cron), Vietnamese description, server preview via existing `POST /v2/setup/workflows/{id}/schedule/preview-dates` with resolved relative dates, overlap note ("không chạy chồng"); exported for TeachActivatePanel | ✅ component; ⚠️ preview shows ONE firing until the backend honours `count` (REQUEST R1); no preview before activation (REQUEST R2) |
| R-16 | Run page `/runs/:id`: live stream `/runs/{id}/events` via `subscribeSse` (ordering by seq, replay de-dup, reconnect with `Last-Event-ID`), map items i/N with row label + status, `awaiting_login{row_label, profile}` card with "Tôi đã đăng nhập" (`POST /devices/jobs/{job_id}/retry`, existing route) and "Mở trang đăng nhập trên máy" (`POST /devices/probes` → matching probe by origin+profile → `POST /devices/probes/{id}/open-login`), run_result summary card; polling now also covers `pending/awaiting_login/awaiting_approval` | ✅ (`RunLiveView`, `LoginWaitCard`, `RunSummaryCard`, `useRunLive`, `runLiveModel`) |

## 2. Files (all mine; nothing outside the list)

- Changed: `services/ui-v2/src/components/recording/StepEditorTable.tsx` (host prop), `stepEditorModel.ts` (generic move/remove/setSelector + teach section), `src/lib/sse.ts` (id, headers, `subscribeSse`), `src/pages/WorkflowRun.tsx` (typed form), `src/pages/RunResult.tsx` (live view + summary).
- New: `components/recording/{RecordingEditor,RecordingParamsPanel,ParamSchemaRow,ExpectationsEditor,StepTeachCells}.tsx`, `components/recording/{paramRules,paramSchemaModel}.ts`; `components/runs/{TypedRunField,RunLiveView,LoginWaitCard,RunSummaryCard}.tsx`, `components/runs/{runFormModel,runLiveModel,useRunLive}.ts`; `components/wizard/schedule/{SchedulePicker.tsx,scheduleModel.ts}`; `lib/recordingStepsApi.ts`, `lib/deviceProbesApi.ts`.
- Tests (new): `components/recording/{paramRules,paramSchemaModel,stepEditorModel.teach}.test.ts`, `RecordingEditor.test.tsx`; `components/runs/{runLiveModel.test.ts,RunLiveView.test.tsx,RunSummaryCard.test.tsx}`; `components/wizard/schedule/{scheduleModel.test.ts,SchedulePicker.test.tsx}`; `lib/sse.subscribe.test.ts`; `pages/WorkflowRun.typed.test.tsx`.
- Largest `.tsx`: `RecordingEditor.tsx` 177 LOC (all ≤ 300). `pages/workflowRunInputs.ts` untouched.
- NOT written (de-dup with S2-I1, §13.1.3): `lib/workflowParamSetsApi.ts` — S2-I1's `lib/teachParamSetApi.ts` already wraps the same route, a second client would be a second path; `api.getRunSummary` — `RunSummaryCard` reuses S2-I1's `teachRunResultApi.summary` + `countLabel` + `verifiedNarrative` (same `["run-summary", id]` query key as `TeachRunResultCard`). `lib/api.ts` is therefore unchanged.

## 3. Contracts (both sides read)

- `GET/PUT /recordings/{id}/steps` ↔ `RecordingStepsView` / `RecordingStepListPut` / `RecordingStepListSaved` (field-for-field copy in `recordingStepsApi.ts`; PUT body `{steps}` with original `seq`, open objects, `_id` stripped).
- `GET/PUT /recordings/{id}/params` ↔ `RecordingParamSchema` (closed: payload built by `toSchemaPayload`, exactly the 12 `RecordingParam` keys; `expectations` null when empty). 422 `CodedFieldError {loc,msg,type,key,reason}` parsed by `codedFieldErrors`.
- Run form ↔ `recording_params.workflow_inputs` output `{name,type,label,required,source,format?,values?,min?,max?,default?}` (enum values key is `values`, relative default `{relative, format}`).
- `/runs/{id}/events` frames = `sse_drain` envelope `{event, data, ts}` with SSE `id` = bus seq; `map_item` / `awaiting_login` / `run_result` shapes = `RunMapItemEvent` / `RunAwaitingLoginEvent` / `RunResultEvent`.
- `POST /devices/probes` `{workflow_id}` → `{items: DeviceSessionProbe[]}`; `POST /devices/probes/{id}/open-login` → `DeviceOpenLoginAck`; `POST /devices/jobs/{job_id}/retry`.
- Preview: `POST /v2/setup/workflows/{id}/schedule/preview-dates` `{cron_expression, timezone, default_inputs, count:3}` → today `{resolved, next_fire, timezone}`; client also reads `firings[]` if the server adds it (pydantic ignores the extra `count`).

## 4. Tests (real numbers)

- Baseline on clean HEAD `2d04f15` (temporary detached worktree, removed after): `npm run check:fe` exit 0; `vitest` **77 files / 689 passed, 0 failed** ⇒ no pre-existing reds.
- Now (shared worktree, includes S2-I1's in-progress work): `npm run check:fe` **exit 0** (eslint `--max-warnings=0`, fe-tokens 0 violations, `tsc`, e2e tsc); `npm run test` **95 files / 784 passed, 0 failed**. Mine: 11 files / 51 tests.
- Mutation check (each reverted after): drop seq de-dup in `applyRunFrame` ⇒ red; renumber seq in `toStepListPayload` ⇒ 2 red (model + editor); re-introduce name-based date guessing in `fieldType` ⇒ red.
- `scripts/secret-scan.sh` on my paths: CLEAN. Grep `tax|hoadon|reconciliation` in my production files: none.
- Context7: no new dependency; APIs used are the repo's existing React 19 / TanStack Query v5 / react-router 6 patterns (versions per package.json, unchanged).

## 5. Decisions (for spec §D-19)

- AD-S2I2-1 Studio keeps its own save path (`/skills/{id}/recordings/{rid}` renumbering + `session_phase_end`); `host` defaults to `studio` so the Studio page is untouched. The teach host uses `/recordings/{id}/steps` (keeps seq). Same table component, two hosts (R-3).
- AD-S2I2-2 Param edits are locked while the step list has unsaved changes and vice-versa (a bind must point at the SAVED version's seq; a step save mints a new version and would discard unsaved params).
- AD-S2I2-3 Proposed param type from the SHAPE of the recorded value (date regex ⇒ `date` + format from the separator; first/second date ⇒ `date_from`/`date_to`, relative last month — Q2). Deterministic, editable, never by name.
- AD-S2I2-4 Run form: an empty field whose default is relative is omitted from the payload — the ONE resolver (server) computes it at run time; no client-side relative resolver.
- AD-S2I2-5 Schedule preview is server-only (one resolver). The picker asks for `count:3` and renders `firings[]` when present, else the single `next_fire` with a note.
- AD-S2I2-6 "Mở trang đăng nhập" = create probes for the workflow, open-login on the probe matching (origin, profile_mode, profile_key); an `awaiting_login` frame carries no probe id.
- AD-S2I2-7 Live stream only while the run is non-terminal; finished runs read `GET /runs/{id}/summary` directly.

## 6. REQUESTS TO OTHER OWNERS

- R1 (backend/orchestrator, `routes_workflows_schedule.preview_schedule_dates`): honour `count` (≤ 5) and return `firings: [{at, resolved}]` for the next N firings (croniter loop, same resolver) — R-12 "xem trước 3 lần kế". FE already reads it.
- R2 (backend/orchestrator): a workflow-less preview (e.g. `POST /schedule/preview` same body) so the teach activation panel can preview BEFORE activation (today the route needs an owned `wf_id`).
- R3 (backend, R-5): `POST /v2/workflows/{id}/run` does not validate typed params at start — a bad value only fails later at `replay_payload` send time. Validate with `recording_params.validate_params` at run start and answer `422` CodedFieldError `param_invalid{key, reason}` (`loc=["body","inputs",key]`); the form already maps it to the field.
- R4 (backend): activation (`TeachActivateBody.schedule`) takes the cron but no timezone — add `timezone` so the picker's zone is stored (today always `Asia/Ho_Chi_Minh`).
- R5 (S2-I1): `lib/teachParamSetApi.ts::coerceParamValue/inputTypeOf` duplicate the value rules — please use `components/recording/paramRules.ts::checkParamValue` (one client mirror). Embed `RecordingEditor` / `SchedulePicker` per §0.
- R6 (S2-I1, guides — docs/guide/user-guide.html VN + agentops-user-guide.html EN), screens + copy:
  1. *Thẻ bước máy → "Các bước đã ghi"*: badges "Có vẻ là nhiễu: …", "Điểm gửi", "Tham số: …"; buttons "Bỏ N bước có vẻ là nhiễu", "Lưu danh sách bước" (tạo phiên bản mới; bằng chứng chạy thử cũ hết hiệu lực), per step "Loại: Chỉ đọc / Ghi / gửi", "Là bước gửi", "Là tham số".
  2. *"Tham số có kiểu"*: Khoá, Nhãn, Kiểu (Chữ/Số/Số nguyên/Ngày/Ngày giờ/Danh sách chọn/Có-không), Nguồn giá trị (Cố định/Nhập khi chạy/Ngày tương đối/Theo danh sách (lặp)), Định dạng trên trang, Mốc ngày (Đầu/Cuối tháng trước…), Bắt buộc, Kiểm tài khoản tại bước + Cách so (Trùng khớp/Có chứa); "Kỳ vọng khi chạy thử" (loại tệp, cột bắt buộc, số dòng, kiểm đúng tài khoản); "Lưu tham số".
  3. *Chạy quy trình*: ô theo kiểu, gợi ý "Để trống = Đầu tháng trước (tính lúc chạy)", lỗi ngay dưới ô.
  4. *Lịch chạy*: Lặp lại / Thứ / Ngày trong tháng / Giờ chạy / Múi giờ / Biểu thức cron; "Các lần chạy kế tiếp"; "Nếu lượt trước chưa xong khi tới giờ, lần chạy đó được bỏ qua".
  5. *Lượt chạy*: thẻ "Đang chạy" (lượt i/N + nhãn dòng + trạng thái Chờ/Đang chạy/Xong/Lỗi/Chờ đăng nhập/Sai tài khoản), "Đăng nhập cho: …" + "Tôi đã đăng nhập" + "Mở trang đăng nhập trên máy", "Tóm tắt kết quả".

## 7. Debt (orchestrator writes the ledger)

| # | Sev | Area | Description | Proposed fix |
|---|---|---|---|---|
| D-1 | P3 | ui | Studio host still saves via `/skills/{id}/recordings/{rid}` (renumbering) — two save routes for one table | move Studio onto `/recordings/{id}/steps` once that route covers the manual login-boundary move |
| D-2 | P3 | ui | `paramRules.ts` mirrors server constants (formats, limits) by hand | generate from `recording-param-schema.schema.json` / expose a constants route |
| D-3 | P3 | ops | overlap SKIP is Temporal's default — no notice when a firing is skipped (spec D-10 "có báo") | emit a notice on skipped firings |
| D-4 | P3 | ui | run page subscribes only while non-terminal; map progress of finished runs is not shown | read map item state from a run-steps route |
