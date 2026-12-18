/**
 * Tiêu đề lịch của DatePicker (issue #3392): nút tháng trước/sau + hai ô chọn nhanh tháng và
 * năm. Chọn tháng/năm giữ nguyên ngày trong tháng (kẹp cuối tháng, kẹp min/max) qua
 * `withMonthYear` ở `datePickerModel.ts`. Mọi màu qua token (rules §3.7).
 */
import { ChevronLeft, ChevronRight } from "lucide-react";
import { MONTH_NAMES, monthLabel, monthYearOf, withMonthYear, yearOptions } from "./datePickerModel";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  prev: { id: "shell.date-picker.prev-month", defaultMessage: "Tháng trước", description: "aria-label nút sang tháng trước" },
  next: { id: "shell.date-picker.next-month", defaultMessage: "Tháng sau", description: "aria-label nút sang tháng sau" },
  monthSelect: { id: "shell.date-picker.month-select", defaultMessage: "Chọn tháng", description: "aria-label ô chọn nhanh tháng trong lịch" },
  yearSelect: { id: "shell.date-picker.year-select", defaultMessage: "Chọn năm", description: "aria-label ô chọn nhanh năm trong lịch" },
});

const NAV_BTN =
  "grid h-8 w-8 shrink-0 place-items-center rounded-lg text-muted transition hover:bg-card-2 hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";
const SELECT =
  "min-w-0 rounded-lg border border-line bg-card px-1.5 py-1 text-sm font-semibold text-ink transition hover:bg-card-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

export interface DatePickerHeaderProps {
  /** Id của vùng nhãn tháng (đọc màn hình) mà lưới `aria-labelledby` trỏ tới. */
  headingId: string;
  /** Ngày đang focus trong lưới; tháng/năm của nó là tháng/năm đang xem. */
  focusIso: string;
  today: string;
  min?: string;
  max?: string;
  onShift(n: number): void;
  /** Chuyển lịch sang ngày mới (đã kẹp min/max); không kéo focus vào lưới. */
  onJump(iso: string): void;
}

export function DatePickerHeader({ headingId, focusIso, today, min, max, onShift, onJump }: DatePickerHeaderProps) {
  const my = monthYearOf(focusIso);
  const year = my?.year ?? 0;
  const month0 = my?.month0 ?? 0;
  return (
    <div className="mb-2 flex items-center justify-between gap-1">
      <button type="button" aria-label={t(MSG.prev)} onClick={() => onShift(-1)} className={NAV_BTN}>
        <ChevronLeft className="h-4 w-4" aria-hidden="true" />
      </button>
      <div className="flex min-w-0 flex-1 items-center justify-center gap-1">
        <select
          aria-label={t(MSG.monthSelect)}
          value={month0}
          onChange={(e) => onJump(withMonthYear(focusIso, year, Number(e.target.value), min, max))}
          className={SELECT}
        >
          {MONTH_NAMES.map((name, i) => (
            <option key={name.id} value={i}>{t(name)}</option>
          ))}
        </select>
        <select
          aria-label={t(MSG.yearSelect)}
          value={year}
          onChange={(e) => onJump(withMonthYear(focusIso, Number(e.target.value), month0, min, max))}
          className={SELECT}
        >
          {yearOptions(focusIso, today, min, max).map((y) => (
            <option key={y} value={y}>{y}</option>
          ))}
        </select>
      </div>
      <button type="button" aria-label={t(MSG.next)} onClick={() => onShift(1)} className={NAV_BTN}>
        <ChevronRight className="h-4 w-4" aria-hidden="true" />
      </button>
      {/* Nhãn tháng cho lưới (aria-labelledby) + thông báo khi đổi tháng; chọn thấy qua hai ô trên. */}
      <div id={headingId} aria-live="polite" className="sr-only">
        {monthLabel(focusIso)}
      </div>
    </div>
  );
}
