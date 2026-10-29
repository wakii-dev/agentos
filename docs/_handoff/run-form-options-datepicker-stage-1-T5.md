# Handoff — run-form-options-datepicker · Stage 1 · T-5 (2026-10-29)

Spec: `docs/specs/run-form-options-datepicker.html` (R-5; §Design `inputTypeLabel`). Chưa commit.

## File đổi (services/ui-v2)

| File | Thay đổi |
|------|----------|
| `src/lib/labels.ts` | + bảng `INPUT_TYPE` + `export function inputTypeLabel(type: string \| null \| undefined, opts?: { hasChoices?: boolean }): string` |
| `src/lib/labels.test.ts` | + `describe("inputTypeLabel …")` — 17 test mới (14 kiểu trong `it.each` + hoa thường/trim/null + kiểu lạ + `hasChoices`) |
| `src/components/workflows/WorkflowStructure.tsx` | `WorkflowInputSummary`: `{input.type \|\| "Dữ liệu"}` → `inputTypeLabel(input.type, { hasChoices: input["x-agentos-options-from"] != null })`; giữ hậu tố " · Bắt buộc"/" · Không bắt buộc" |
| `src/components/workflows/WorkflowStructure.test.tsx` | MỚI — 2 test (dịch kiểu + hậu tố; có `x-agentos-options-from` ⇒ "Danh sách chọn") |
| `src/pages/WorkflowRun.tsx` | chỉ `hint={input.type}` → `hint={inputTypeLabel(input.type)}` + 1 dòng import |

`types.ts` không đổi.

## Map (lower-case + trim)

""/text/string → Chữ · number → Số · integer → Số nguyên · date → Ngày · datetime → Ngày giờ ·
enum → Danh sách chọn · boolean → Có/Không · file → Tệp · file[] → Nhiều tệp · table → Bảng dữ liệu ·
array → Danh sách · object → Đối tượng · khác → Dữ liệu. `null`/`undefined` → Chữ (như "").
`opts.hasChoices === true` ⇒ Danh sách chọn bất kể type.

## Ghi chú

- Test component theo khuôn repo: không dùng jest-dom (`toBeTruthy()` / `toBeNull()`).
- Ô tệp ở `WorkflowRun.tsx` không truyền `hasChoices` (input file không có nguồn lựa chọn).

## Exit gate

```
npx vitest run src/lib/labels.test.ts src/components/workflows/WorkflowStructure.test.tsx \
  src/pages/WorkflowRun.upload.test.tsx src/pages/WorkflowRun.typed.test.tsx
 ✓ src/lib/labels.test.ts (30 tests)
 ✓ src/components/workflows/WorkflowStructure.test.tsx (2 tests)
 ✓ src/pages/WorkflowRun.upload.test.tsx (4 tests)
 ✓ src/pages/WorkflowRun.typed.test.tsx (5 tests)
 Test Files  4 passed (4)
      Tests  41 passed (41)

npx tsc --noEmit                → exit 0, không lỗi
npx eslint --quiet src/lib/labels.ts src/components/workflows/WorkflowStructure.tsx src/pages/WorkflowRun.tsx
                                → exit 0, không lỗi
```
