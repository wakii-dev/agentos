# run-form-options-datepicker — Stage 2 · T-6 Cowork (form hint + DatePicker)

> Spec R-2, R-4 · nhánh `feat/run-form-options-datepicker` · 2026-10-29 · CHƯA commit (chờ B test).
> Đọc trước: `run-form-options-datepicker-stage-1-T4.md` (DatePicker Portal).

## File tạo / sửa (`apps/cowork/`)

| File | Trạng thái | Ghi chú |
|---|---|---|
| `src/form.ts` | sửa | `FormField` thêm `readonly value_hints?: readonly (string \| null)[]` (display-only, cùng độ dài `values`). `isFormField` không bắt buộc; `validateValues` không đổi. 129 LOC |
| `src/form.test.ts` | sửa | +2 test (`value_hints` optional; giá trị submit vẫn là nhãn trần — nhãn kèm " · hint" bị từ chối) |
| `src/ui/FormCardView.tsx` | sửa | option enum = nhãn + (hint ? ` · ${hint}` : ""), `value` giữ nhãn trần. `type === "date"` ⇒ `<DatePicker id="field-<name>" value onChange required>` + `<input type="hidden" name data-testid="field-<name>">` mang ISO (khuôn `FileControl` sẵn có) — giữ `id`/label `htmlFor`, `name`, `data-testid`, cách cập nhật `values`. 188 LOC (≤300) |
| `src/ui/FormCardView.test.tsx` | mới | 4 test: option text/value với và không có hint; `date` render DatePicker (text `dd/MM/yyyy`, label gắn đúng ô, nút "Mở lịch", không còn `input[type=date]`, testid mang ISO); gõ `05/11/2026` + chọn ngày trong lịch ⇒ submit ISO `2026-11-12`; xoá rỗng ⇒ "Thiếu từ ngày." chặn submit |

**KHÔNG tạo** `src/ui/datePickerModel.ts` / `src/ui/DatePicker.tsx` / test tương ứng (xem mục khác biệt).

## Khác biệt so với plan (OQ-5 "port 2 bản") — cần orchestrator/B xác nhận

OQ-5 được chốt với giả định Cowork có hệ style riêng. **Đã kiểm trên code: không đúng.** `apps/cowork/vite.config.ts` alias `@` → `services/ui-v2/src` (comment: *"components + design tokens come from services/ui-v2, so the portal and Cowork share one look, not two copies"*), `src/theme.css` `@import` `styles.css` của ui-v2 + `@source "../../../services/ui-v2/src/components"` (Tailwind sinh class cho component dùng chung), và 38 import `@/components/ui` sẵn có; `ui.tsx` của ui-v2 đã re-export `DatePicker` ở T-4.

⇒ Cowork dùng **`import { DatePicker } from "@/components/ui"`** — cùng canonical path mọi primitive khác của Cowork đang đi (rules §13.1 "cấm mở đường thứ hai", §6.4 DRY). Copy 2 bản sẽ tạo đúng cái nợ "DatePicker trùng 2 bản" mà spec định ghi, trong khi repo đã có cơ chế chia sẻ. Hành vi/a11y vì thế **y hệt** Portal (cùng file), không có bản port để lệch.

- Nợ TD "DatePicker trùng 2 bản — cần shared package": **KHÔNG phát sinh** với cách này. Nếu B vẫn muốn 2 bản theo OQ-5 nguyên văn, cần nói rõ lý do (vd tách cây build Tauri khỏi ui-v2) — khi đó mới ghi TD. Đề nghị orchestrator cập nhật spec §Design "Cowork" + OQ-5 + §Tasks T-6 theo thực tế này.
- Lưu ý sẵn có từ T-4 (import vòng `DatePicker` ↔ `ui.tsx`): Cowork import qua `@/components/ui` nên đi cùng đường với test ui-v2 đã pass; vitest Cowork cũng pass. Popover `absolute` chưa tự lật — trong thẻ chat Cowork không thấy `overflow-hidden` ở `FormCardView`, chưa kiểm `CardView` ngoài phạm vi.

## Hợp đồng biên đã so

- Server → Cowork: `value_hints?: (string|null)[]` song song `values` (spec §Design "Thẻ form chat"); `hints[i]` falsy ⇒ không hint. Thiếu khoá ⇒ render như cũ (test `kind`).
- Cowork → server: `values[name]` cho `date` vẫn ISO `yyyy-MM-dd` (test submit `2026-11-12`); enum vẫn nhãn trần. `validateValues` không đổi.
- Test cũ `views.test.tsx` `getByTestId("field-start_date").value === "2026-10-20"` vẫn đúng nhờ hidden input.

## Kết quả lệnh (cwd `apps/cowork`)

Môi trường: `apps/cowork/node_modules` **chưa cài** và không được phép cài. Đã chạy bằng cách symlink tạm `node_modules → ../../services/ui-v2/node_modules` (vitest 3.2.7, tsc 5.9.3 — KHÔNG phải bản pin của Cowork vitest 5.0.5 / TS 7.0.2), kèm config vitest tạm stub `@tauri-apps/api/*` (gói này không có trong ui-v2). Symlink + config tạm đã xoá; `git status apps/cowork` chỉ còn 4 file trên.

```
npx vitest run src/form.test.ts src/ui/FormCardView.test.tsx src/ui/views.test.tsx
  ✓ form.test.ts (13)  ✓ FormCardView.test.tsx (4)  ✓ views.test.tsx (7)  → 24 passed, 0 failed
npx tsc --noEmit
  35 lỗi, TẤT CẢ do thiếu gói @tauri-apps/api (TS2307 ở src/ipc*.ts, DecisionView/SiteGrantDecision/
  WriteConfirmDecision + TS7006 implicit any `event` kéo theo) — 0 lỗi ở form.ts / FormCardView.tsx / 2 file test.
  (`panels.test.tsx` không grep thấy FormCardView ⇒ không chạy. eslint: Cowork không có cấu hình ⇒ bỏ.)
wc -l src/ui/FormCardView.tsx → 188 ; src/form.ts → 129
```

**T-8 phải chạy lại** `npm run test` + `npm run typecheck` trên máy có `npm ci` cho Cowork để xác nhận trên toolchain pin.
