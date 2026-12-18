/**
 * Nút "Khoảng ngày" của tab "Tổng quan" (spec insights-ticket-dashboard R-18): mở hai ô ngày (từ, đến), không giới hạn
 * độ dài. Ngày đầu sau ngày cuối, hoặc thiếu một ngày ⇒ báo lỗi NGAY TẠI CHỖ và không gọi `onApply` (nên không có
 * lần gọi API nào với khoảng sai). Khoảng đang dùng nằm trên URL (`overviewUrl.ts`), component này chỉ giữ bản nháp
 * của hai ô trong lúc mở. Ngày tính theo ngày tạo ticket trên Jira, giờ Việt Nam — FE không tính ngày nào.
 */
import { useId, useRef, useState } from "react";
import { Calendar } from "lucide-react";
import { Button, DatePicker } from "@/components/ui";
import { cn } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import { isIsoDay } from "@/components/insights/overviewUrl";
import type { DateRange } from "@/lib/insightsTicketsApi";

const MSG = defineMessages({
  open: { id: "misc.insights.tickets.range.open", defaultMessage: "Khoảng ngày", description: "Nút mở bộ chọn khoảng ngày của tab Tổng quan" },
  group: { id: "misc.insights.tickets.range.group", defaultMessage: "Chọn khoảng ngày tạo trên Jira", description: "Nhãn a11y của hộp chọn khoảng ngày" },
  from: { id: "misc.insights.tickets.range.from", defaultMessage: "Từ ngày", description: "Nhãn ô ngày bắt đầu của khoảng ngày" },
  to: { id: "misc.insights.tickets.range.to", defaultMessage: "Đến ngày", description: "Nhãn ô ngày kết thúc của khoảng ngày" },
  hint: { id: "misc.insights.tickets.range.hint", defaultMessage: "Tính theo ngày tạo ticket trên Jira. Không giới hạn độ dài.", description: "Chú thích trong hộp chọn khoảng ngày" },
  apply: { id: "misc.insights.tickets.range.apply", defaultMessage: "Áp dụng", description: "Nút áp dụng khoảng ngày đã chọn" },
  missing: { id: "misc.insights.tickets.range.missing", defaultMessage: "Hãy chọn đủ ngày bắt đầu và ngày kết thúc.", description: "Lỗi khi thiếu một trong hai ngày của khoảng ngày" },
  order: { id: "misc.insights.tickets.range.order", defaultMessage: "Ngày bắt đầu không được sau ngày kết thúc.", description: "Lỗi khi ngày bắt đầu sau ngày kết thúc" },
});

export function DateRangePicker({ range, onApply }: { range: DateRange | null; onApply: (range: DateRange) => void }) {
  const [open, setOpen] = useState(false);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [error, setError] = useState("");
  const toggleRef = useRef<HTMLButtonElement | null>(null);
  const ids = useId();
  const panelId = `${ids}-panel`;

  const toggle = () => {
    if (!open) {
      setFrom(range?.from ?? "");
      setTo(range?.to ?? "");
      setError("");
    }
    setOpen(!open);
  };
  const apply = () => {
    if (!isIsoDay(from) || !isIsoDay(to)) return setError(t(MSG.missing));
    if (from > to) return setError(t(MSG.order));
    setError("");
    setOpen(false);
    onApply({ from, to });
  };

  return (
    <div className="relative" data-testid="date-range">
      <button
        ref={toggleRef}
        type="button"
        onClick={toggle}
        aria-pressed={range !== null}
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        data-testid="date-range-toggle"
        className={cn(
          "inline-flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-sm font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
          range ? "bg-accent/10 text-accent" : "bg-card text-muted hover:text-ink",
        )}
      >
        <Calendar className="h-4 w-4" aria-hidden="true" />
        {t(MSG.open)}
      </button>
      {open && (
        <div
          id={panelId}
          role="group"
          aria-label={t(MSG.group)}
          data-testid="date-range-panel"
          onKeyDown={(e) => {
            if (e.key === "Escape") {
              e.stopPropagation();
              setOpen(false);
              toggleRef.current?.focus();
            }
          }}
          className="absolute right-0 top-full z-30 mt-2 flex w-72 max-w-[calc(100vw-2rem)] flex-col gap-3 rounded-2xl border border-line bg-card p-4 shadow-[var(--shadow-float)]"
        >
          <div className="flex flex-col gap-1">
            <label htmlFor={`${ids}-from`} className="text-xs font-medium text-ink">{t(MSG.from)}</label>
            <DatePicker
              id={`${ids}-from`} value={from}
              aria-invalid={error ? true : undefined} aria-describedby={error ? `${ids}-error` : undefined}
              onChange={(v) => { setFrom(v); setError(""); }}
            />
          </div>
          <div className="flex flex-col gap-1">
            <label htmlFor={`${ids}-to`} className="text-xs font-medium text-ink">{t(MSG.to)}</label>
            <DatePicker
              id={`${ids}-to`} value={to}
              aria-invalid={error ? true : undefined} aria-describedby={error ? `${ids}-error` : undefined}
              onChange={(v) => { setTo(v); setError(""); }}
            />
          </div>
          <p className="text-xs text-muted">{t(MSG.hint)}</p>
          {error && <p id={`${ids}-error`} role="alert" className="text-xs text-status-err" data-testid="date-range-error">{error}</p>}
          <Button onClick={apply} data-testid="date-range-apply">{t(MSG.apply)}</Button>
        </div>
      )}
    </div>
  );
}
