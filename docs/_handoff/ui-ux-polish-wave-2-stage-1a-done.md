# ui-ux-polish-wave-2 — Stage 1A done (R-A1 · R-A2 · R-A3 · R-A4 · R-A8, cột phải trang Dạy việc)

Không commit, không push. Không sửa cột trái (TeachFileDrop, TeachChatPanel) và không sửa `e2e/*`.

## File
**Tạo** (`services/ui-v2/src/components/teach/`):
- `teachStepModel.ts` (75 dòng, thuần): `TeachStepId`, `TEACH_STEP_IDS`, `teachSteps()`, `defaultTeachStep()`, `deviceCardIds()`.
- `TeachDraftSteps.tsx` (188): tablist 4 bước + tabpanel + thanh dưới; sở hữu `useState opened`.
- `TeachStepActions.tsx` (122): thanh dưới + dòng lý do.
- `TeachUnderstandingStep.tsx` (91) ①, `TeachStepsStep.tsx` (115) ②, `TeachTrialStep.tsx` (86) ③.
- Test: `teachStepModel.test.ts` (15 test), `TeachDraftSteps.test.tsx` (20 test).

**Sửa**:
- `pages/TeachWorkflow.tsx` (154): cột phải = `<TeachDraftSteps>`; bỏ `lg:overflow-y-auto` (còn `lg:overflow-hidden`), bỏ `activationReadiness`.
- `TeachActivatePanel.tsx` (149): bỏ nút + dòng lý do, bỏ props `blockedReason`, `onActivate`; thêm `export activationBlockReason(form, gateReason)`.
- `TeachStepItem.tsx` (130): props mới `rules?: string[]`, `onDevice?: boolean`.
- `TeachOwnerPicker.tsx` (122): bỏ `max-h-72 overflow-y-auto scrollbar-ui` (luật ô tìm > 6 giữ).
- `teachDraftModel.ts`: `export` `ACTIVATABLE_TRIAL_STATUS` (đổi 1 từ khoá, kiểu `ReadonlySet<string>`).
- i18n: `src/i18n/en/teach.json`, `src/i18n/vi.json` (do `i18n:extract`).

**Xoá**: `TeachDraftPanel.tsx`, `TeachRulesPanel.tsx` (đã grep caller, cập nhật hết import). Baseline `scripts/.fe-i18n-baseline.tsv` chỉ đổi EOL ⇒ đã `git checkout`.

## Props / kiểu mới
- `TeachDraftSteps({ teach: UseTeachSession, deviceActions: UseTeachDeviceSteps, sessionId: string|null, onOpenForm })`.
- `TeachStepActions({ step, draft, trial, trialStale, trialRunning, activating, form: TeachActivateForm, onGo, onRunTrial, onActivate })`.
- `TeachStepsStep({ state, dispatch, onSay, deviceActions, onOpenForm, sessionId })`, `TeachTrialStep({ trial, trialStale, trialError })`, `TeachUnderstandingStep({ draft })`.
- `teachSteps({draft, trial, trialStale, form: {name, workerId}, held}) → {id, state: "done"|"warn"|"todo", count}[]`.

## Cách khởi tạo bước
`const [opened, setOpened] = useState<TeachStepId|null>(null)`; bước hiện = `opened ?? defaultTeachStep(input)`. Effect đặt `opened` đúng một lần khi `state.draft` từ null sang có giá trị (giá trị bằng đúng bước đang hiện ⇒ không giật). Sau đó chỉ người dùng đổi (bấm tab, phím ←/→/Home/End, nút thanh dưới). Polling/HYDRATE không đổi bước. Không đụng `teachReducer`.
`defaultTeachStep` = bước đầu chưa `done`; `held` ⇒ ④. Bước ④ không bao giờ `done`.

## Bảng trạng thái (đúng spec, 1 điểm tôi quyết định)
① done = có tóm tắt, count = số câu còn thiếu (`draftUnderstanding.openQuestions`). ② done = ≥1 bước, count = `openRuleQuestions` + `draftRuleGaps`. ③ done = có kết quả, không cũ, status ∈ `ACTIVATABLE_TRIAL_STATUS`; count 1 khi kết quả chặn. ④ count = thiếu tên + thiếu người phụ trách. Quy ước hiển thị: count > 0 ⇒ `warn` (số, token status-err) kể cả khi điều kiện done đã thoả.

## Thanh dưới
① "Tiếp: Các bước" · ② "Chạy thử" (khoá khi `!draft || trialRunning || 0 bước`; bấm ⇒ `runTrial()` rồi mở ③; Spinner khi chạy) · ③ `readiness.ready` ⇒ "Tiếp: Kích hoạt", còn lại "Chạy thử lại" (đã có kết quả) / "Chạy thử" · ④ "Kích hoạt quy trình" (payload y như `TeachActivatePanel` cũ; khoá khi `activationBlockReason !== "" || activating`). Khi `state.held` ⇒ ẩn cả thanh.
Lý do: MỘT phần tử, id `teach-step-reason`: ④ `data-testid="teach-activate-blocked"` (= `activationBlockReason(form, gate)`), ②/③ `data-testid="teach-readiness-reason"` (= `activationReadiness.reason`, hiện cả khi `ready` mà có ghi chú "simulated" như cũ), ① không có. Nút có `aria-describedby` trỏ tới nó khi nó hiện.

## Khoá i18n
Mới (`teach.draft-steps.*`): `tablist`, `understand`, `steps`, `trial`, `activate-tab`, `state-done`, `state-warn`, `state-todo`, `next-steps`, `next-activate`, `trial-again`, `activate`. Mới ở `teach.step-item.*`: `on-device` ("Trên máy"), `rules` ("Quy tắc xử lý"). Chuyển nhà, giữ id: `teach.draft-panel.*` (region, các chuỗi ①②③), `teach.rules-panel.{intro,gaps,gap-step,gap-tag,gaps-hint}`, `teach.activate-panel.activating`. Bỏ: `teach.rules-panel.{region,title,unnamed}` (đã xoá khỏi EN). EN "Chạy thử" = "Test" (theo glossary sẵn có `teach.draft-panel.trial`). `npm run check:i18n` OK.

## Test thêm / sửa và lý do
- Thêm `teachStepModel.test.ts`, `TeachDraftSteps.test.tsx` (tablist 4 tab đúng thứ tự, bấm đổi tabpanel, ArrowRight/Left/Home/End + focus, roving tabindex, ô ✓/số, khởi tạo bước một lần không giật, nút từng bước, một phần tử lý do + `aria-describedby`, ④ không còn nút trong vùng, held ẩn thanh).
- `pages/TeachWorkflow.layout.test.tsx` VIẾT LẠI: giữ test #1649 (lưới + min-w-0); thêm đếm vùng cuộn: ở mỗi bước ①–④ (và ④ với 7 người phụ trách) cột phải có đúng 1 phần tử class chứa `overflow-y-auto` và đó là tabpanel. Lý do: panel cũ bị stub, `lesson` không còn là con trực tiếp của cột phải. Đã kiểm đỏ: trả `max-h-72 overflow-y-auto` cho `TeachOwnerPicker` ⇒ 3 test đỏ (2 ở layout, 1 ở OwnerPicker).
- `TeachOwnerPicker.test.tsx`: test "nằm trong khung cuộn" đổi thành khẳng định KHÔNG có `overflow-y-*`/`max-h-*` (R-A3).
- `TeachActivatePanel.test.tsx`: Harness dựng thêm `TeachStepActions step="activate"` trên cùng `state.form`; "chưa chạy thử" đổi từ truyền `blockedReason` sang `trial: null`. Hành vi khẳng định giữ nguyên. `TeachHeldActivation.test.tsx`, `teachSchedulePreview.test.tsx`: bỏ prop `blockedReason`/`onActivate`.
- `teachComposerHints.test.tsx`: test TeachRulesPanel/TeachDraftPanel chuyển sang `TeachStepsStep` (cùng khẳng định: `teach-rule-gaps`, "1 bước", thân bước lặp). `teachPendingModel.test.tsx`: test bước chờ render `TeachStepsStep` + `TeachStepActions step="steps"` (lý do "1 bước đang chờ" nay ở thanh dưới).
- `pages/TeachWorkflow.activate.test.tsx`: mock `TeachActivatePanel` giữ `activationBlockReason` thật; mở tab ④/② trước khi đọc prop (panel chỉ mount ở bước của nó). `TeachWorkflow.unavailable.test.tsx`: bỏ 2 `vi.mock` của file đã xoá.
- `teachInv1.test.ts` (ngoài danh sách file ban đầu, buộc phải sửa): thêm `"TeachDraftSteps.tsx": ["opened"]` vào allowlist `useState` giao diện thuần. Stage 2 cũng có thể sửa file này (TeachFileDrop/TeachChatPanel) ⇒ cẩn thận xung đột một dòng.

## Kết quả lệnh (services/ui-v2)
- `npm run check:fe`: xanh (eslint max-warnings=0, tokens 0 vi phạm, i18n failures=0, tsc, tsc e2e).
- `npx vitest run src/components/teach src/pages/TeachWorkflow src/components/wizard`: 48 file passed (0 fail).
- Chưa kiểm (không có trình duyệt ở stage này): `clientHeight` thật của tabpanel ở 1440×900 và nút "Chạy thử" bấm được thật (`elementFromPoint`); cần E2E `teach.spec.ts` "chạy thử ⇒ có phán quyết" ở stage 3. Cấu trúc đã theo đúng chỉ dẫn: cột phải `flex-col min-h-0 lg:overflow-hidden`, section `flex-1 min-h-0 flex-col`, thanh bước/dưới `shrink-0`, tabpanel `min-h-0 lg:flex-1 lg:overflow-y-auto`; dưới `lg` không đặt chiều cao/overflow.

## Quyết định tự đưa ra
1. Chỉ mount nội dung bước đang mở (không giữ các bước khác `hidden`) ⇒ "Dạy từng bước" chỉ mount ở ②; ô tên/người phụ trách vẫn bền vì nằm trong `state.form`.
2. Bấm "Chạy thử" ở ② tự mở ③ để thấy kết quả.
3. Nhãn "Trên máy" tính từ thẻ có thao tác `fetch`/`tool_call` ghi từ bản ghi (`deviceCardIds`, cùng vị từ `isDeviceOp` với `deviceSteps`), khớp quy tắc bước theo `TeachStepView.id` = `card.id` = `RuleStepView.stepId`.
4. Ở ③ khi đã đạt chỉ còn "Tiếp: Kích hoạt" (đúng spec); muốn chạy thử lại thì về ②.
5. Ô trạng thái tab `aria-hidden`, trạng thái nằm ở `title` ⇒ tên truy cập của tab chỉ là "Hiểu việc", "Các bước"…
6. Câu hỏi chặn của rule_questions tính ở cả ① (câu còn thiếu) và ② (câu hỏi quy tắc chặn), đúng bảng spec.
7. `deviceActions` truyền xuống cả khi rỗng; không đổi `TeachDeviceStepsPanel` (giữ nguyên thao tác).

## Bộ chọn E2E cần đổi ở stage 3 (chưa sửa)
Mặc định mở "bước đầu tiên chưa xong" nên MỌI chỗ dưới đây phải bấm tab trước: `draftPanel(page).getByRole("tab", { name: /…/ }).click()`. Thanh dưới nằm TRONG `section[aria-label="Bản nháp quy trình"]` nhưng NGOÀI `section[aria-label="Kích hoạt quy trình"]` và ngoài mọi `article`.
- `teach.spec.ts:115` đếm `/^\d+ bước$/` ⇒ mở ② (có `.first()`, cũng khớp bộ đếm khung máy).
- `:226` "Chưa có gì — hãy mô tả việc bên trái" ⇒ ① (mặc định khi chưa có bản nháp).
- `:329` article "Các bước sẽ làm" ⇒ ②. `:340`, `:440`, `:447` `article.first()` ⇒ ① (bản nháp có bước thì mặc định là ③/②, phải bấm ①).
- `:348-364` & `:469-472` article "Kết quả chạy thử" ⇒ ③; nút "Chạy thử" (`:351`, `:470`) nằm ở thanh dưới ⇒ bấm ở ② hoặc ③ (bấm ở ② tự sang ③); `teach-readiness-reason` (`:364`) KHÔNG còn trong article ③ ⇒ đổi sang `draftPanel(page).getByTestId(...)` (ở ②/③).
- `:368-390` & `:475-479`: `panel = activatePanel(page)` vẫn dùng cho ô tên/`input[name="teach-owner"]` (mở ④ trước); nhưng nút "Kích hoạt quy trình" (`:374`, `:479`) và `teach-activate-blocked` (`:376`, `:387`) nay ở thanh dưới ⇒ định vị qua `draftPanel(page)`, không qua `panel`.
- `:400` "Xem chi tiết" ⇒ ②.
- `mcp-onboarding.spec.ts:112-116, 146-147` `[data-step-system=…]`, "Chờ duyệt" ⇒ ②; `:36,128` `devicePanel` ("Bước làm trên máy", `device-step`) ⇒ ②.
- `teach-lesson.spec.ts:38,49-65,83-87` `lesson-panel`, `skill-card`, `lesson-resume`, `exam-result`, "Bắt đầu dạy từng bước" ⇒ ② (khung chỉ mount ở ②).
- `teach-recorded.spec.ts:51-63` `device-step`, `device-test-pass` (trang Dạy việc) ⇒ ②; `:80+` (`teach-run-result`) là trang khác, không đổi.
Không đổi: `section[aria-label="Bản nháp quy trình"]`, `"Kích hoạt quy trình"`, `"File mẫu"`, `"Trò chuyện dạy việc"`, `data-testid="lesson-panel"`, `teach-rule-gaps` (nay ở ②).

## Lưu ý cho orchestrator
- `src/i18n/vi.json` và `src/i18n/en/teach.json` cũng chứa khoá của agent khác (vd `teach.screenshot-step-cells.*`, `teach.recording-*` đã có sẵn trong working tree trước lượt của tôi); tôi chỉ thêm/xoá khoá của cột phải. Cần chạy lại `npm run i18n:extract` + `check:i18n` sau khi gộp các stage.
- `docs/_handoff/ui-ux-polish-wave-2-stage-1b-done.md` do agent khác ghi, tôi không đụng.