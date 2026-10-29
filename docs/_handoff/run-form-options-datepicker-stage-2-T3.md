# run-form-options-datepicker — Stage 2 · T-3 Portal form chạy (agent E)

> Spec R-1…R-4 · nhánh `feat/run-form-options-datepicker` · 2026-10-29 · CHƯA commit (chờ B test).
> Đọc: `stage-1-T4.md` (DatePicker), `stage-1-T5.md` (inputTypeLabel). BE `GET /v2/workflows/{id}/input-options` do agent D làm song song — hợp đồng cố định như §Design.

## File đổi (`services/ui-v2/`)

| File | Thay đổi |
|---|---|
| `src/lib/types.ts` | `WorkflowInput` + `"x-agentos-options-from"?: unknown` + `choices?: InputChoice[]` (lựa chọn tĩnh đã nạp); mới `InputChoice {value, label, hint: string \| null}`, `WorkflowInputOptions {options: Record<name, {choices, error}>}` |
| `src/lib/api.ts` | `workflowInputOptions(id)` → `call("/v2/workflows/{id}/input-options")` (nhóm "Chạy quy trình"; qua `lib/http.ts`) |
| `src/lib/kbCardTypes.ts` | `KbFormField.value_hints?: (string \| null)[]` — **lệch danh sách file**: `KbFormField` được định nghĩa ở `kbCardTypes.ts` (tách khỏi `kbTypes.ts` theo budget §6.2; `kbTypes.ts` chỉ `export type *`). Sửa đúng nơi định nghĩa, `kbTypes.ts` không đổi. |
| `src/components/runs/runFormModel.ts` | + `hasOptionsSource`, `FieldChoices`, `staticChoices`, `fieldChoices`, `choicesReady`, `NO_CHOICES_MESSAGE`, `MISSING_OPTIONS_MESSAGE`; `fieldError(input, raw, choices?)` kiểm ô có danh sách (xem dưới). `typedRunPayload` KHÔNG đổi. |
| `src/components/runs/TypedRunField.tsx` | MỘT nhánh `<select>` (`SelectControl`) cho cả 3 nguồn danh sách; prop mới `options?: FieldChoices & {onRetry?}`; `type === "date"` ⇒ `<DatePicker>`; `datetime` giữ native. 160 LOC. + export `choiceText`, `RUN_FIELD`. |
| `src/pages/WorkflowRun.tsx` | `useQuery({queryKey: ["workflow-input-options", id], queryFn: api.workflowInputOptions, retry: false, enabled: có ô hasOptionsSource})`; truyền `options` + `fieldError(..., options)`; Thử lại ⇒ `refetch()`; nút Chạy thêm điều kiện `optionsBlocking`. 181 LOC. |
| `src/components/kb/intentFormModel.ts` | + `fieldChoices(field)`; `fieldInput` gắn `choices` khi có `value_hints` |
| Test | MỚI `src/components/runs/TypedRunField.test.tsx` (13), MỚI `src/components/kb/intentFormModel.test.ts` (4); SỬA `src/pages/WorkflowRun.typed.test.tsx` (mock thêm `workflowInputOptions`; 2 test date đổi sang DatePicker; +5 test ô có nguồn) |

Không sửa file khác. Không thêm thư viện. Mọi màu qua token (`text-status-err`, `border-line`, `bg-card-2`…); không raw fetch; `aria-busy`/`aria-describedby`/`role="alert"`/`aria-label` nút Thử lại.

## Shape `FieldChoices` + luật

```ts
type FieldChoices = { choices: InputChoice[]; error: string | null; loading: boolean };
```

- `fieldChoices(input, {data?, error, loading})` (trang chạy → ô): `loading` ⇒ `{[], null, true}`; request lỗi ⇒ `{[], formatApiError(err, "Không lấy được danh sách lựa chọn."), false}`; **ô có nguồn vắng trong `options`** ⇒ `{[], "Máy chủ không trả danh sách cho ô này.", false}` (fail-loud, không coi là rỗng hợp lệ); còn lại ⇒ `{entry.choices, entry.error, false}`.
- `choicesReady(s)` = `!loading && error === null && choices.length > 0`. Nút Chạy disabled khi có ô `hasOptionsSource && required && !choicesReady` (OQ-6 fail-closed).
- `TypedRunField` ưu tiên danh sách: prop `options` → `input.choices` (tĩnh) → ô có nguồn nhưng không được truyền `options` ⇒ select rỗng (KHÔNG ô chữ) → `enum` ⇒ dựng từ `enum_values` (hint null) → không có ⇒ nhánh cũ. Option text = `label` + (`hint` ? ` · ${hint}` : ``). `loading` ⇒ select disabled + option "Đang lấy danh sách…" + `aria-busy`; `error` ⇒ select disabled + `<p role="alert" id="run-<name>-options-error">` (nối vào `aria-describedby`) + Button ghost `aria-label="Thử lại lấy danh sách <label>"` gọi `onRetry`.
- `fieldError(input, raw, choices?)`: ô có danh sách (nguồn hoặc tĩnh) ⇒ `choices.length === 0` → bắt buộc hoặc đã có giá trị ⇒ "Chưa có danh sách để chọn.", tuỳ chọn trống ⇒ ok; có danh sách ⇒ `checkParamValue({type:"enum", enum_values: choices.map(value)})` (tái dùng, "Giá trị không nằm trong danh sách cho phép." / "Bắt buộc nhập."). Không có `choices` tham số ⇒ dùng `staticChoices(input)`.
- Payload run không đổi: select `value` = `choice.value` → `typedRunPayload` đi nhánh text (string) như trước. Test: `{ leave_type: "ODY" }`.

## Map `value_hints` (thẻ chat)

`intentFormModel.fieldChoices(field)`: `values` + `value_hints` là mảng ⇒ `choices = values.map((v, i) => ({value: v, label: v, hint: hints.length === values.length ? hints[i] ?? null : null}))` — **value = label** vì chat gửi nhãn (shape `values` của thẻ không đổi, server `choice_for` khớp nhãn). Lệch độ dài ⇒ vẫn có `choices` nhưng bỏ hint (degrade-to-resolvable, không chặn người dùng). Không có `value_hints` ⇒ `choices` không gắn ⇒ nhánh `enum_values` như cũ. `fieldInput` giữ `values` để `typedRunPayload` kiểm enum như trước. IntentFormCard không đổi (dùng lại `TypedRunField`).

## DatePicker trong form

`TypedRunField` truyền `id`, `value` (ISO|""), `onChange`, `onBlur`, `required`, `disabled`, `aria-invalid`, `aria-describedby`. Không truyền `min/max` (ruleOf min/max là số). Test cũ `type === "date"` native đã đổi: ô hiển thị `dd/MM/yyyy` (placeholder `dd/mm/yyyy`), có nút "Mở lịch"; `fireEvent.change` với `"01/10/2026"` ⇒ payload `date_from: "2026-10-01"` (giá trị submit không đổi — R-4).

## Kết quả lệnh (cwd `services/ui-v2`)

```
npx vitest run src/components/runs src/pages/WorkflowRun.upload.test.tsx src/pages/WorkflowRun.typed.test.tsx \
  src/components/kb/IntentFormCard.test.tsx src/components/kb/intentFormModel.test.ts
  → PASS (57) FAIL (0)   [TypedRunField 13 · intentFormModel 4 · WorkflowRun.typed 10 · upload 4 · IntentFormCard 9 · runs khác 17]
npx tsc --noEmit                                   → No errors found
npx eslint --quiet <10 file đổi + test>            → No issues found
wc -l TypedRunField.tsx 160 · WorkflowRun.tsx 181 · runFormModel.ts 199 · intentFormModel.ts 109   (≤ 300 / 500)
Kiểm thêm: vitest approvals/insights/guard/Approvals PASS (66) · KbChatIntent + DatePicker + workflows PASS (22)
```

## Ghi chú cho T-8 / review

- Chuỗi copy mới: "Đang lấy danh sách…", "— Chọn —", "Thử lại", "Chưa có danh sách để chọn.", "Máy chủ không trả danh sách cho ô này.", "Không lấy được danh sách lựa chọn." — đặt ở `TypedRunField.RUN_FIELD` + `runFormModel` (chưa đưa vào `lib/labels.ts`; nếu muốn gom thì T-8).
- `optionsQuery.isFetching` dùng làm `loading` ⇒ bấm Thử lại thấy select "Đang lấy danh sách…" rồi mới ra kết quả.
- Lỗi SSO (`reason == sso_required`) hiện nguyên câu của hub trong `entry.error` — chưa có nút "đăng nhập hệ thống" riêng như chat (spec R-3 chỉ yêu cầu câu + Thử lại); ghi OQ nếu B muốn nút SSO.
- Hướng dẫn VN/EN (R-7) chưa cập nhật — thuộc Stage 3 (T-8).
