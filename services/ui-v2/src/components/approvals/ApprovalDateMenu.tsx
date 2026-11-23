/**
 * Nội dung menu "Ngày tạo" (spec approvals-filter-v2 R-3): chọn nhanh + hai ô dd/mm/yyyy (DatePicker dùng
 * chung). Giữ nháp hai đầu: khoảng sai (Từ > Đến) báo lỗi tại ô và KHÔNG áp dụng; bộ lọc đổi từ ngoài
 * (Xoá lọc, gỡ chip) thì nháp đồng bộ lại — chỉnh state ngay lúc render, không dùng effect.
 */
import { useId, useState } from "react";
import { DatePicker, Field } from "@/components/ui";
import { FILTER_MSG } from "@/components/approvals/ApprovalFilterBar.messages";
import { dateRangeInvalid, type ApprovalFilters } from "@/lib/approvalFilters";
import { cn } from "@/lib/format";
import { t } from "@/lib/i18n";

/** Ngày địa phương `yyyy-mm-dd` của (hôm nay − n ngày). */
function localDate(daysAgo: number): string {
  const d = new Date();
  d.setDate(d.getDate() - daysAgo);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

const PRESETS = [
  { days: 0, msg: FILTER_MSG.presetToday },
  { days: 6, msg: FILTER_MSG.preset7 },
  { days: 29, msg: FILTER_MSG.preset30 },
] as const;

export function ApprovalDateMenu({ filters, onChange }: {
  filters: ApprovalFilters;
  onChange: (patch: Partial<ApprovalFilters>) => void;
}) {
  const uid = useId();
  const [draft, setDraft] = useState({ from: filters.from, to: filters.to });
  const [seen, setSeen] = useState({ from: filters.from, to: filters.to });
  if (seen.from !== filters.from || seen.to !== filters.to) {
    setSeen({ from: filters.from, to: filters.to });
    setDraft({ from: filters.from, to: filters.to });
  }
  const error = dateRangeInvalid({ ...filters, ...draft });
  const errorId = `${uid}-error`;
  const setDate = (key: "from" | "to", value: string) => {
    const next = { ...draft, [key]: value };
    setDraft(next);
    if (!dateRangeInvalid({ ...filters, ...next })) onChange(next);
  };
  const applyPreset = (days: number) => {
    const range = { from: localDate(days), to: localDate(0) };
    setDraft(range);
    onChange(range);
  };

  return (
    <>
      <div className="flex flex-wrap gap-2">
        {PRESETS.map((p) => (
          <button
            key={p.days}
            type="button"
            onClick={() => applyPreset(p.days)}
            className={cn(
              "rounded-lg border border-line bg-card px-2.5 py-1 text-xs font-medium text-ink transition hover:bg-card-2",
              "focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
            )}
          >
            {t(p.msg)}
          </button>
        ))}
      </div>
      {(["from", "to"] as const).map((key) => (
        <Field key={key} id={`${uid}-${key}`} label={t(key === "from" ? FILTER_MSG.dateFrom : FILTER_MSG.dateTo)}>
          <DatePicker
            id={`${uid}-${key}`}
            value={draft[key]}
            onChange={(v) => setDate(key, v)}
            aria-invalid={error || undefined}
            aria-describedby={error ? errorId : undefined}
          />
        </Field>
      ))}
      {error && <p id={errorId} role="alert" className="text-xs text-status-err">{t(FILTER_MSG.dateOrder)}</p>}
    </>
  );
}
