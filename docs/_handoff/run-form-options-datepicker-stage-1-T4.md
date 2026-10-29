# run-form-options-datepicker — Stage 1 · T-4 DatePicker Portal (agent B)

> Spec R-4 · nhánh `feat/run-form-options-datepicker` · 2026-10-29 · CHƯA commit (chờ B test).
> KHÔNG nối vào `TypedRunField` (Stage 2 / T-3 làm).

## File tạo / sửa (`services/ui-v2/`)

| File | Trạng thái | LOC |
|---|---|---|
| `src/components/datePickerModel.ts` | mới — model thuần (không DOM/React) | 169 |
| `src/components/datePickerModel.test.ts` | mới — 19 test | |
| `src/components/DatePicker.tsx` | mới — component | 244 (≤300) |
| `src/components/DatePicker.test.tsx` | mới — 13 test | |
| `src/components/ui.tsx` | sửa — CHỈ thêm `export { DatePicker, type DatePickerProps } from "./DatePicker";` | +2 |

Không thêm thư viện. Icon: `lucide-react` `Calendar`, `ChevronLeft`, `ChevronRight`.

## Props (`DatePickerProps`)

```ts
{ id: string; value: string /* ISO yyyy-MM-dd | "" */; onChange(next: string): void; onBlur?(): void;
  min?: string; max?: string; disabled?: boolean; required?: boolean;
  "aria-invalid"?: boolean; "aria-describedby"?: string }
```

Hành vi:
- Ô text là `TextInput` (`id` = prop `id`, nên `<Field id>` / `<label htmlFor>` gắn được), hiển thị `dd/MM/yyyy`, placeholder `dd/mm/yyyy`, `inputMode="numeric"`.
  Gõ ngày hợp lệ và nằm trong min/max ⇒ `onChange(ISO)`; xoá rỗng ⇒ `onChange("")`; không hợp lệ hoặc ngoài min/max ⇒ không gọi; blur ⇒ text trả về `formatDisplay(value)`, rồi gọi `onBlur?.()`.
- Nút `aria-label="Mở lịch"` (`aria-haspopup="dialog"`, `aria-expanded`) bật/tắt popover `role="dialog" aria-modal="true" aria-label="Chọn ngày"`.
- Header: nút "Tháng trước" / "Tháng sau" + nhãn "Tháng 10 năm 2026" (`aria-live="polite"`, là label của grid). Lưới `<table role="grid">` 6×7, tuần bắt đầu Thứ 2 (T2…CN), ô `role="gridcell"` có `aria-selected`, `aria-label` = "Thứ ba, 20/10/2026", hôm nay có `aria-current="date"`, ngày ngoài min/max có `aria-disabled="true"` (bấm không chọn được). Roving tabindex (chỉ ô đang focus có `tabIndex=0`).
- Phím: ←→ ±1 ngày, ↑↓ ±7, PageUp/PageDown ±1 tháng, Home/End đầu/cuối tuần (đều bị kẹp trong min/max); Enter/Space chọn; Esc đóng + focus về nút lịch; Tab/Shift+Tab xoay trong popover; mousedown ngoài wrapper ⇒ đóng.
- Chọn ngày ⇒ `onChange(ISO)` (chỉ khi khác value) + đóng + focus về ô text.
- Màu: chỉ token (`bg-card`, `bg-card-2`, `border-line`, `text-ink`, `text-muted`, `bg-accent`, `text-accent`, `text-accent-ink`, `ring-accent`, `shadow-[var(--shadow-card)]`). Không fetch, không `window.location`.

## Hàm export của model (`datePickerModel.ts`) — Cowork port y hệt

| Export | Chữ ký | Ghi chú |
|---|---|---|
| `WEEKDAY_SHORT` | `readonly ["T2","T3","T4","T5","T6","T7","CN"]` | header cột |
| `isValidIso` | `(iso) => boolean` | phải là ngày có thật |
| `parseDisplay` | `(text) => string \| null` | `dd/MM/yyyy` (nhận cả `d/M/yyyy`, trim) → ISO |
| `formatDisplay` | `(iso) => string` | ISO → `dd/MM/yyyy`; "" nếu rỗng/không hợp lệ |
| `todayIso` | `(now = new Date()) => string` | theo giờ máy |
| `addDays` | `(iso, n) => string` | tính bằng UTC |
| `addMonths` | `(iso, n) => string` | kẹp về cuối tháng (31/01 +1 → 28/02) |
| `startOfWeek` / `endOfWeek` | `(iso) => string` | Thứ 2 / Chủ nhật |
| `isOutOfRange` | `(iso, min?, max?) => boolean` | so sánh chuỗi ISO |
| `clampIso` | `(iso, min?, max?) => string` | |
| `DayCell` (type) | `{ iso; day; inMonth }` | |
| `monthGrid` | `(iso) => DayCell[][]` | 6 tuần × 7 ngày |
| `monthLabel` | `(iso) => string` | "Tháng 10 năm 2026" |
| `dayAriaLabel` | `(iso) => string` | "Thứ ba, 20/10/2026" |
| `navigateKey` | `(key, iso, min?, max?) => string \| null` | null nếu không phải phím điều hướng |
| `initialFocus` | `(value, today, min?, max?) => string` | value nếu hợp lệ, không thì today; có kẹp |

## Test (32 test, tất cả pass)

- Model (19): parse/format + ngày không có thật (31/02, năm nhuận), todayIso, addDays qua năm, addMonths kẹp, tuần bắt đầu T2, min/max/clamp, lưới 6×7 (ô đầu 28/09/2026), nhãn VN, 8 phím điều hướng, kẹp biên, initialFocus.
- Component (13): ISO hiển thị dd/MM/yyyy; gõ tay ⇒ ISO, xoá ⇒ ""; gõ không hợp lệ ⇒ không gọi onChange + blur trả về giá trị cũ; dialog/grid/42 gridcell/aria-selected/focus ô đã chọn/nút tháng; hôm nay `aria-current` (giả lập ngày); click chọn ⇒ onChange + đóng + focus ô text; ArrowRight/PageDown/Enter; Esc ⇒ đóng + focus nút lịch; click ngoài đóng; Tab/Shift+Tab xoay vòng; min/max ⇒ aria-disabled, click bị bỏ qua, phím kẹp biên; gõ tay ngoài min ⇒ không gọi; disabled.
- jest-axe: KHÔNG có trong devDependencies ⇒ không có test axe (không thêm dep, theo §13).

## Kết quả lệnh (cwd `services/ui-v2`)

```
npx vitest run src/components/datePickerModel.test.ts src/components/DatePicker.test.tsx
  ✓ datePickerModel.test.ts (19)  ✓ DatePicker.test.tsx (13)  → PASS (32) FAIL (0)
npx tsc --noEmit                    → No errors (exit 0)
npx eslint --quiet src/components/DatePicker.tsx src/components/datePickerModel.ts src/components/ui.tsx
  (thêm cả 2 file test)             → No issues (exit 0)
wc -l src/components/DatePicker.tsx → 244
```

## Ghi chú cho Stage 2 / T-3 / T-6

- `DatePicker.tsx` import `TextInput` từ `@/components/ui`, còn `ui.tsx` re-export `DatePicker` ⇒ import vòng. Hiện chạy được vì `TextInput` chỉ dùng lúc render (test import qua `./ui` vẫn pass). Nếu bundler cảnh báo thì tách `TextInput` ra file riêng.
- `TextInput` không forward ref ⇒ để trả focus về ô text, code tìm `input` trong wrapper (`wrapRef.current.querySelector("input")`).
- Text đang gõ dở không bị ghi đè khi `value` đổi mà vẫn khớp (vd gõ "1/2/2026" ⇒ giữ nguyên, blur mới chuẩn hoá thành "01/02/2026").
- Popover định vị `absolute top-full left-0` (w-72, z-30); chưa tự lật khi gần mép dưới viewport. Nếu dùng trong thẻ chat bị `overflow-hidden` thì T-3 cần kiểm tra.
- Cowork (T-6): copy nguyên `datePickerModel.ts` + test; component chỉ thay token/primitive theo cây Cowork.
