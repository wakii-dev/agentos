# run-form-options-datepicker — Execution Prompt
> Plan: docs/specs/run-form-options-datepicker.html (B duyệt 2026-10-29) · Stages: 3 · Deliverables: T-1..T-8

## TASK            Form chạy quy trình (Portal) nạp dropdown từ tool đọc MCP (`x-agentos-options-from`, kèm `hint` = số ngày tối đa), DatePicker design-system cho ô ngày (Portal + Cowork), Việt hoá nhãn kiểu dữ liệu; pack `hr-leave-request` 1.3.2 chỉ là dữ liệu dùng cơ chế.
## WORKING DIR     /Users/hungnt49/Workplace/agentos, nhánh `feat/run-form-options-datepicker` (tách từ `ci` @ 5f9ae312)
## CONTEXT         Mục tiêu B: **MR sẵn sàng review**. KHÔNG deploy kind local, KHÔNG chạy docker (máy yếu). PG test không có local ⇒ pytest PG chạy trên CI; local chỉ: ruff, `python -c import`, vitest, tsc.
                   Chat lane đã nạp lựa chọn qua `intent/slot_options.py` → `tools/mcp_options.load_options` (trả `list[tuple[value,label]]`). Thẻ duyệt: `api/_approval_options.py`. Form chạy Portal: `pages/WorkflowRun.tsx` → `components/runs/TypedRunField.tsx` + `runFormModel.ts` (chưa có nạp lựa chọn). Cowork: `apps/cowork/src/form.ts` + `ui/FormCardView.tsx` (cùng hợp đồng thẻ form, cây build riêng).
## QUYẾT ĐỊNH B    OQ-1 giữ Từ ngày/Đến ngày (không "Số ngày"). OQ-2 DatePicker component mới. OQ-3 maxLeaveDays chỉ hiển thị. OQ-4 Portal form chạy + chi tiết + chat + Cowork. OQ-5 port DatePicker 2 bản + nợ TD. OQ-6 nạp lỗi ⇒ chặn Chạy (fail-closed) + Thử lại.
## CONSTRAINTS     rules §0 (harness), §3.2 (không tên use case trong code production), §3.7 (token semantic, typed api, a11y), §6.2 (budget: routes 400, .tsx 300, khác 500 LOC), §6.3 (không os.getenv ngoài config), §13 (đọc trước khi viết, không bịa symbol, không mở đường thứ hai, không thêm cờ/dep ngoài spec). KHÔNG commit trong stage. Không thêm thư viện mới.

## STAGES (DAG)
### Stage 1 — song song, không trùng file
| Agent | T | FILES TO WRITE |
|---|---|---|
| A | T-1 hợp đồng `hint` BE | `services/runtime/tools/mcp_options.py`, `services/runtime/intent/slot_options.py`, `services/runtime/intent/slot_derive.py`, `services/api/_approval_options.py`, `services/runtime/ai/chat_card_form.py`, `services/runtime/workforce_seed/pack_checks.py`, test cạnh test hiện có (`services/tests/test_mcp_options.py`, `test_intent_slot_options.py`, test của chat_card_form/_approval_options/pack_checks) |
| B | T-4 DatePicker Portal | `services/ui-v2/src/components/DatePicker.tsx` (mới), `services/ui-v2/src/components/datePickerModel.ts` (mới), `*.test.ts(x)` cạnh đó, `services/ui-v2/src/components/ui.tsx` (chỉ thêm re-export). KHÔNG đụng `TypedRunField.tsx` (Stage 2 nối) |
| C | T-5 nhãn kiểu | `services/ui-v2/src/lib/labels.ts`, `services/ui-v2/src/components/workflows/WorkflowStructure.tsx` (+ test mới cạnh), `services/ui-v2/src/pages/WorkflowRun.tsx` (CHỈ dòng hint ô tệp `hint={input.type}`) |
- Exit gate: A: `ruff check <files>` + `bash scripts/lint-guardrails.sh` trên file đổi không BLOCK + `.venv/bin/python -c "import services.runtime.tools.mcp_options, services.runtime.intent.slot_options, services.runtime.intent.slot_derive, services.api._approval_options, services.runtime.ai.chat_card_form, services.runtime.workforce_seed.pack_checks"`; pytest ghi `chưa chạy (không PG)` nếu không có PG. B/C: `cd services/ui-v2 && npx vitest run <test files>` + `npx tsc --noEmit` + `npx eslint --quiet <files>`.
- Handoff: `docs/_handoff/run-form-options-datepicker-stage-1-done.md` (gộp 3 handoff T-1/T-4/T-5)

### Stage 2 — Reads: stage-1-done
| Agent | T | FILES TO WRITE |
|---|---|---|
| D | T-2 BFF input-options | `services/api/routes_v2_workflows.py` (route mới), `services/api/_run_form_options.py` (mới), `services/runtime/ai/metrics.py` (counter), `services/tests/test_run_form_options.py` (mới) |
| E | T-3 Portal form | `services/ui-v2/src/lib/types.ts`, `lib/api.ts`, `components/runs/runFormModel.ts`, `components/runs/TypedRunField.tsx` (select có nguồn + DatePicker cho date), `pages/WorkflowRun.tsx`, `components/kb/intentFormModel.ts`, `lib/kbTypes.ts` (value_hints), tests cạnh |
| F | T-6 Cowork | `apps/cowork/src/form.ts`, `apps/cowork/src/ui/DatePicker.tsx` (port từ Portal), `apps/cowork/src/ui/datePickerModel.ts`, `apps/cowork/src/ui/FormCardView.tsx`, tests cạnh |
| G | T-7 pack 1.3.2 | `services/runtime/workforce_seed/packs/hr-leave-request.json`, `services/tests/test_leave_pack_aegis.py`, fixture test nếu cần |
- Exit gate: như Stage 1 theo loại file; `python scripts/pack_lint.py services/runtime/workforce_seed/packs/hr-leave-request.json`.
- Handoff: `docs/_handoff/run-form-options-datepicker-stage-2-done.md`

### Stage 3 — T-8 đóng MR
Senior review (§8.8, tự patch) → scan (§9) → hướng dẫn VN/EN (R-7) → tracker + spec §Tasks + TECHDEBT (nợ shared DatePicker package) → báo B test trên CI → B xác nhận rồi mới commit + MR vào `ci`.

## ORCHESTRATOR    đọc lại spec mỗi stage · chạy stage bằng sub-agent external-coder · verify exit gate bằng lệnh · FAIL ⇒ §13.3 · ghi handoff · stage kế
## ERROR RECOVERY  agent trả thiếu ⇒ chạy lại phần thiếu scope hẹp · không PG ⇒ ghi `pytest chưa chạy local` (CI chạy) · Context7 không có ⇒ `unverified`
## FINAL EXIT      R/T 100% ✅ (trừ E2E CI do B) · vitest/tsc/eslint/ruff xanh · review 0 P0–P1 · scan CLEAN · chờ B test rồi commit
