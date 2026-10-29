# run-form-options-datepicker — Senior review Pass 1 (2026-10-29)

> Spec: `docs/specs/run-form-options-datepicker.html` · Nhánh `feat/run-form-options-datepicker` · Reviewer: senior architect (sub-agent). Không commit. Không docker/kind. Không có PG local ⇒ test cần `client`/`pg_store` KHÔNG chạy (để CI).

## 1. Scope ✅/❌ (code + wired + test)

| ID | Deliverable | Trạng thái | Bằng chứng |
|---|---|---|---|
| R-1 / T-2 / T-3 | Form chạy nạp lựa chọn qua `GET /v2/workflows/{id}/input-options` → `load_options` (một cửa), dropdown value=`leaveTypeCode` | ✅ | `routes_v2_workflows.py:91` · `_run_form_options.py` · `WorkflowRun.tsx` useQuery · `TypedRunField` select · vitest `WorkflowRun.typed` "nạp danh sách qua api.workflowInputOptions" · pytest `test_run_form_options.py` (PG, chờ CI) |
| R-2 / T-1 | Hint `maxLeaveDays` đi cả 3 bề mặt (`Choice.hint` → BFF `hint`; chat `value_hints` song song `values`; Cowork option text) | ✅ | `mcp_options.OptionsHint.render` · `slot_options._offered` · `chat_card_form._build_field` · `intentFormModel.fieldChoices` · `FormCardView` enum · 56→59 pytest thuần pass · Cowork vitest 24 pass |
| R-3 | Fail-loud: lỗi theo ô + Thử lại + ô bắt buộc chặn Chạy; SSO giữ nguyên câu hub | ✅ | `runFormModel.fieldChoices/choicesReady` · `WorkflowRun.optionsBlocking` · `SelectControl` role=alert + Thử lại · vitest 4 case lỗi/loading/thiếu ô |
| R-4 / T-4 | DatePicker design-system (token, a11y, bàn phím, focus trap, Esc, click ngoài, gõ tay dd/MM/yyyy) ở Portal + chat + Cowork; submit vẫn ISO | ✅ (lưu ý jest-axe, mục 4) | `DatePicker.tsx` 244 LOC + `datePickerModel.ts` · 13 vitest · `TypedRunField` type=date · Cowork `FormCardView` date → DatePicker + hidden ISO · typed payload test xanh |
| R-5 / T-5 | `inputTypeLabel` một map, trang chi tiết + hint ô tệp | ✅ | `lib/labels.ts` · `WorkflowStructure.tsx` · `WorkflowRun.tsx` hint tệp · vitest labels + WorkflowStructure |
| R-6 / T-7 | Pack 1.3.2: `pack_version` + `workflow.version`, hint ở input `leave_type` + tool `createLeaveRequest.leaveTypeCode`, không đổi step/tool | ✅ (pack_lint/seed trên CI) | `hr-leave-request.json` · `pack_checks.check_option_sources` dùng `parse_source` (hint format được kiểm lúc seed) · `test_leave_pack_aegis.py` (PG) |
| R-7 | Hướng dẫn VN/EN | ⬜ (agent khác đang làm song song — không đụng) | — |
| T-6 | Cowork `form.ts` + `FormCardView.tsx` dùng chung DatePicker qua alias `@` | ✅ | vitest Cowork 24/24 (qua symlink tạm node_modules ui-v2 + stub `@tauri-apps/api`, đã xoá) |
| T-8 | Đóng MR | ❌ còn: contracts-gen (TD-2281, gate G), R-7, pytest PG trên CI, scan §9, E2E CI | — |

## 2. Finding

| Sev | file:line | Mô tả | Đã patch? |
|---|---|---|---|
| P2 | `services/api/_run_form_options.py` `_reason` ↔ `services/runtime/intent/slot_options.py::prepare` | Hai bản chép cùng câu lỗi tiếng Việt + luật giữ nguyên câu SSO (vi phạm §6.4 DRY; lệch chữ về sau sẽ không ai thấy) | ✅ Gộp thành `slot_options.load_failure_reason(exc, title)`, hai nơi dùng chung; test `test_the_failure_sentence_is_one_wording_for_chat_and_run_form` (đỏ khi gỡ) |
| P2 | `services/ui-v2/src/components/DatePicker.tsx` (ô text) | `inputMode="numeric"` ⇒ bàn phím số iOS/Android không có phím `/` ⇒ không gõ tay được `dd/MM/yyyy` trên mobile (trái R-4 "gõ tay cũng nhận") | ✅ Bỏ `inputMode`; assertion trong `DatePicker.test.tsx` ("giá trị ISO hiển thị dd/MM/yyyy") |
| P3 | `services/ui-v2/src/components/workflows/WorkflowStructure.tsx:16` | Cast tay `(input as Record<string, unknown>)["x-agentos-options-from"]` thay cho `hasOptionsSource` đã có (DRY, một chỗ biết tên khoá) | ✅ Dùng `hasOptionsSource(input)` |
| P3 | `services/ui-v2/src/pages/WorkflowRun.tsx` `optionsState.loading = isFetching` | Remount sau `staleTime` 15s ⇒ refetch nền ⇒ select + nút Chạy khoá chớp; ô bắt buộc đã touched chớp "Chưa có danh sách để chọn." (`refetchOnWindowFocus` đã off nên chỉ khi quay lại trang) | ❌ Ledger TD-2283 |
| P3 | `runFormModel.typedRunPayload` | Lúc submit không kiểm giá trị ô có nguồn ∈ `choices` (chỉ `fieldError` hiển thị kiểm); giá trị cũ sau khi Thử lại đổi danh sách vẫn gửi — server (Inside) vẫn fail-loud | ❌ Ledger TD-2284 |
| P3 | `lib/labels.ts::INPUT_TYPE` ↔ `components/recording/paramRules.ts::PARAM_TYPE_LABELS` | Hai bảng nhãn kiểu tiếng Việt chồng 7 khoá ("Có/Không" vs "Có / không") | ❌ Ledger TD-2282 |
| P3 | `DatePicker.tsx` onBlur | Bấm nút lịch làm ô text blur ⇒ parent `onBlur` đánh touched ⇒ ô bắt buộc trống hiện "Bắt buộc nhập." trong lúc lịch đang mở; gõ ngày không có thật rồi blur ⇒ lặng lẽ trả về giá trị cũ, không câu báo | ❌ Ledger TD-2286 |
| P3 | `routes_v2_workflows.py` `v2_workflow_input_options` (và `v2_get_workflow` sẵn có) | Gọi thẳng `routes_workflows.get_workflow(wf_id, p)` ⇒ `Depends(require_lifecycle_permission("workflow.read"))` của route gốc không chạy; còn `current_principal` + tenant scope `_load_owned_workflow`. Khuôn có sẵn trên `ci`, không do nhánh này mở | ❌ Ledger TD-2285 |
| P3 | spec §Verification R-4 | Ghi "jest-axe 0 violation" nhưng ui-v2 không có `jest-axe`/`vitest-axe` (không thêm dep theo §13.1.6); a11y hiện kiểm bằng role/aria/bàn phím trong 13 test | ❌ Ledger TD-2287; ghi Reviewer Log |
| P1 (có sẵn, ledger) | `contracts/schemas/chat-card.schema.json` + generated | `value_hints` chưa vào contract (TD-2281) — pre-commit gate G sẽ chặn commit tới khi `make contracts-gen` | ❌ Chặn T-8 (máy không có toolchain) |

Không thấy: raw palette Tailwind (grep 0), `fetch()` thô, nav ngoài router, `os.getenv` ngoài config, symbol bịa (đã grep: `tenant_of`, `bearer`, `workflow_worker` + `labels._PREFIX_KIND["workflow"]`, `store._conn`, `McpCallError.reason`, `cn`, `lucide-react` dedupe Cowork, token `accent-ink`/`--shadow-card`).

## 3. Boundary

| # | Hai phía | So khớp | Giá trị trace |
|---|---|---|---|
| a | BFF `{"options": {name: {choices:[{value,label,hint}], error}}}` (`_run_form_options._shape`) ↔ `types.WorkflowInputOptions`/`InputChoice{hint: string\|null}` ↔ `runFormModel.fieldChoices` ↔ `TypedRunField.choiceText` | ✅ tên/kiểu/nullable khớp; `hint: None` → `null`; ô vắng ⇒ `MISSING_OPTIONS_MESSAGE` (không coi rỗng) | `{"code":"AL","name":"Phép năm","days":12}` → `Choice("AL","Phép năm","tối đa 12 ngày")` → option "Phép năm · tối đa 12 ngày" value `AL` → run `{leave_type:"AL"}` (vitest `WorkflowRun.typed`:127) |
| b | `slot_options._offered` `{values, value_hints:[str\|None]}` ↔ `chat_card_form._build_field` (copy khi cùng độ dài) ↔ `chat_card_schema._FIELD.value_hints: [string\|null]` ↔ Portal `KbFormField.value_hints?: (string\|null)[]` → `intentFormModel.fieldChoices` (value=label) ↔ Cowork `FormField.value_hints?: readonly (string\|null)[]` → option text | ✅ cùng độ dài, `null` = không hint, nhãn gửi về không đổi (`choice_for` theo nhãn) | `Choice("ODY","Phép năm","tối đa 12 ngày")` → `values:["Phép năm","Nghỉ ốm"], value_hints:["tối đa 12 ngày", null]` (pytest `test_hints_ride_beside…`, `test_chat_card_form_hints`) → Cowork "Phép năm · tối đa 12 ngày" (FormCardView.test) |
| c | Pack `x-agentos-options-from.hint {field, format}` ↔ `mcp_options._parse_hint` (đúng một `{value}`) ↔ `pick` → `OptionsHint.render` ↔ `pack_checks.check_option_sources` (dùng `parse_source` ⇒ hint sai bị chặn lúc seed) | ✅ | `maxLeaveDays=12` → "tối đa 12 ngày"; item thiếu khoá → `None` (`test_a_hint_is_read_per_item…`) |
| d | `_approval_options.choices` items `{value,label,hint}` ↔ FE | ✅ không có consumer FE (grep ui-v2 + Cowork `approvals/.*options` = 0); test `test_approval_amendments` cập nhật `hint: None` | — |
| e | DatePicker `onChange(ISO)` ↔ `checkParamValue(date)` ISO regex ↔ `typedRunPayload` ↔ server `mcp_arg_format` render theo `x-agentos-date-format` | ✅ ISO giữ nguyên; Cowork `validateValues` date regex ISO + hidden input ISO | gõ "01/10/2026" → `2026-10-01` (typed test) |

## 4. Trả lời §13 / §8.2.5

- (a) Vá triệu chứng / case đặc biệt: **không**. Hint là mở rộng hợp đồng DATA (`x-agentos-*`), đi qua `parse_source`/`pick` chung; BFF là facade của `load_options` (một cửa); không có tên use case trong production code.
- (b) File/dòng không trace về spec: **không** (mọi file đổi nằm trong §Tasks T-1…T-7; `docs/devops-deployment/*`, `docs/integrations/*`, `local-fresh-bootstrap-*` ngoài việc này, không review).
- (c) Symbol chưa chắc tồn tại: **không còn** sau grep (xem mục 2).
- (d) Theo khuôn module: có — `_run_form_options` theo khuôn `_approval_options` (store._conn, Choice, một hub call/nguồn); DatePicker theo khuôn `SessionDialogs` adjust-state; FE qua `lib/api.ts`+TanStack; Cowork dùng chung `@/components/ui`.
- Raw palette: **0**. LOC: `routes_v2_workflows.py` 155/400 · `DatePicker.tsx` 244, `TypedRunField.tsx` 160, `WorkflowRun.tsx` 181, `FormCardView.tsx` 188 (≤300) · `mcp_options.py` 241, `slot_options.py` ~215, `_run_form_options.py` ~100 (≤500).

## 5. Kết quả lệnh (sau patch)

```
.venv/bin/python -m pytest --noconftest -q -n 0 services/tests/test_mcp_options.py test_intent_slot_options.py test_chat_card_form_hints.py
  → 59 passed in 1.47s   (test_run_form_options / test_leave_pack_aegis / test_s3_w6_pack / test_approval_amendments cần PG — CI)
uvx ruff check <13 file py đổi>                      → All checks passed!
bash scripts/lint-guardrails.sh (whole-repo)         → exit 0, PASSED WITH WARNINGS: 326 (0 BLOCK; không warning nào ở file đổi)
cd services/ui-v2 && npx vitest run <DatePicker, datePickerModel, runs/*, WorkflowRun.typed+upload, intentFormModel, IntentFormCard, WorkflowStructure, labels>
  → PASS (121) FAIL (0); sau patch chạy lại nhóm DatePicker/WorkflowStructure/runs/WorkflowRun.typed → PASS (54)
npx tsc --noEmit                                     → No errors found
npx eslint --quiet <19 file đổi + test>              → No issues found
cd apps/cowork && vitest (symlink tạm node_modules ui-v2 + stub @tauri-apps/api, đã xoá) form.test + FormCardView.test + views.test
  → 24 passed (24)
```

## 6. VERDICT: **CHƯA SẴN SÀNG** (code review sạch P0–P1; còn việc ngoài tay reviewer)

Còn lại trước MR: (1) `make contracts-gen` cho `value_hints` (TD-2281, gate G) trên máy có toolchain; (2) R-7 hướng dẫn VN/EN (agent song song); (3) pytest PG trên CI: `test_run_form_options.py`, `test_leave_pack_aegis.py`, `test_approval_amendments.py`, `test_s3_w6_pack.py`; (4) scan §9 + E2E CI sau deploy (Playwright form chạy với mock `lc-leave`, chat hint, Cowork), B test rồi commit. Sau 4 mục này ⇒ SẴN SÀNG.
