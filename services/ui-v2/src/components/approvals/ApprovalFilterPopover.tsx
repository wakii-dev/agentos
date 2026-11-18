/**
 * Bảng bộ lọc của trang Phiếu duyệt (spec approvals-filter R-1…R-8, R-11): popover neo dưới thanh lọc,
 * KHÔNG lấy dữ liệu và KHÔNG đụng URL — nhận `filters` + `facets` từ trên xuống, báo thay đổi qua `onChange`.
 * Focus-trap + Esc theo cùng ngữ nghĩa với `sessions/Modal.tsx` (Tab/Shift+Tab xoay vòng, Esc đóng);
 * người gọi (`ApprovalFilterBar`) trả focus về nút mở khi đóng.
 */
import { useEffect, useId, useRef, useState } from "react";
import { Button, Field, TextInput } from "@/components/ui";
import { FILTER_MSG } from "@/components/approvals/ApprovalFilterBar.messages";
import { deciderLabel } from "@/lib/approvalDecider";
import {
  UNSET_TOKEN, dateRangeInvalid, tabHasDecider,
  type ApprovalFacets, type ApprovalFilters, type ApprovalTabId,
} from "@/lib/approvalFilters";
import { cn } from "@/lib/format";
import { t } from "@/lib/i18n";

const FOCUSABLE =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

/** Ngày địa phương `yyyy-mm-dd` của (hôm nay − n ngày) — cùng dạng ô `<input type="date">`. */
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

const OPTION_BASE =
  "rounded-lg border px-2.5 py-1 text-xs font-medium transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

function OptionGroup({ legend, values, selected, caseInsensitive, hasUnset, format, onChange }: {
  legend: string;
  values: string[];
  selected: string[];
  caseInsensitive: boolean;
  hasUnset: boolean;
  format?: (value: string) => string;
  onChange: (next: string[]) => void;
}) {
  const same = (a: string, b: string) => (caseInsensitive ? a.toLowerCase() === b.toLowerCase() : a === b);
  // Giá trị đang chọn (vd từ URL) mà facets không còn: vẫn hiện để người dùng bỏ chọn được.
  const extra = selected.filter((s) => s !== UNSET_TOKEN && !values.some((v) => same(v, s)));
  const options = [...values, ...extra];
  const isOn = (v: string) => selected.some((s) => same(s, v));
  const toggle = (v: string) => onChange(isOn(v) ? selected.filter((s) => !same(s, v)) : [...selected, v]);
  const items = [
    ...options.map((v) => ({ value: v, label: format ? format(v) : v })),
    ...(hasUnset ? [{ value: UNSET_TOKEN, label: t(FILTER_MSG.unset) }] : []),
  ];
  return (
    <fieldset className="min-w-0 border-0 p-0">
      <legend className="mb-2 text-sm font-medium text-ink">{legend}</legend>
      {items.length === 0 ? (
        <p className="text-xs text-muted">{t(FILTER_MSG.noOptions)}</p>
      ) : (
        <div className="flex flex-wrap gap-2">
          {items.map((it) => {
            const on = isOn(it.value);
            return (
              <button
                key={it.value}
                type="button"
                aria-pressed={on}
                onClick={() => toggle(it.value)}
                className={cn(OPTION_BASE, on ? "border-accent bg-accent/10 text-accent" : "border-line bg-card text-ink hover:bg-card-2")}
              >
                {it.label}
              </button>
            );
          })}
        </div>
      )}
    </fieldset>
  );
}

export function ApprovalFilterPopover({ id, tab, filters, facets, onChange, onClear, onClose }: {
  id: string;
  tab: ApprovalTabId;
  filters: ApprovalFilters;
  facets: ApprovalFacets | null | undefined;
  onChange: (patch: Partial<ApprovalFilters>) => void;
  onClear: () => void;
  onClose: () => void;
}) {
  const panelRef = useRef<HTMLDivElement | null>(null);
  const uid = useId();
  // `onClose` qua ref: closure mới mỗi lần render không được làm effect trap chạy lại (cùng lý do TD-0581 ở Modal).
  const onCloseRef = useRef(onClose);
  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    const panel = panelRef.current;
    const focusables = () => Array.from(panel?.querySelectorAll<HTMLElement>(FOCUSABLE) ?? []);
    focusables()[0]?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        onCloseRef.current();
        return;
      }
      if (e.key !== "Tab") return;
      const items = focusables();
      if (items.length === 0) return;
      const first = items[0];
      const last = items[items.length - 1];
      const active = document.activeElement;
      if (!panel?.contains(active) || (e.shiftKey && active === first)) {
        e.preventDefault();
        (e.shiftKey ? last : first).focus();
      } else if (!e.shiftKey && active === last) {
        e.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKey, true);
    return () => document.removeEventListener("keydown", onKey, true);
  }, []);

  // Ô ngày giữ nháp riêng: khoảng sai (Từ > Đến) báo lỗi tại ô và KHÔNG áp dụng (R-3). Nháp đồng bộ lại khi
  // bộ lọc đổi từ ngoài (chip, Xoá tất cả) — chỉnh state ngay lúc render, không dùng effect.
  const [draft, setDraft] = useState({ from: filters.from, to: filters.to });
  const [seen, setSeen] = useState({ from: filters.from, to: filters.to });
  if (seen.from !== filters.from || seen.to !== filters.to) {
    setSeen({ from: filters.from, to: filters.to });
    setDraft({ from: filters.from, to: filters.to });
  }
  const dateError = dateRangeInvalid({ ...filters, ...draft });
  const errorId = `${uid}-date-error`;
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
    <div
      id={id}
      ref={panelRef}
      role="dialog"
      aria-label={t(FILTER_MSG.popoverTitle)}
      className="absolute left-0 top-full z-30 mt-2 flex max-h-[80vh] w-full scrollbar-ui flex-col gap-4 overflow-auto rounded-2xl border border-line bg-card p-4 shadow-[var(--shadow-float)] sm:max-w-md"
    >
      <OptionGroup
        legend={t(FILTER_MSG.groupPriority)}
        values={facets?.priorities ?? []}
        selected={filters.priority}
        caseInsensitive
        hasUnset={facets?.has_no_priority === true}
        onChange={(priority) => onChange({ priority })}
      />
      <OptionGroup
        legend={t(FILTER_MSG.groupProject)}
        values={facets?.projects ?? []}
        selected={filters.project}
        caseInsensitive
        hasUnset={facets?.has_no_project === true}
        onChange={(project) => onChange({ project })}
      />
      <fieldset className="min-w-0 border-0 p-0">
        <legend className="mb-2 text-sm font-medium text-ink">{t(FILTER_MSG.groupDate)}</legend>
        <div className="mb-3 flex flex-wrap gap-2">
          {PRESETS.map((p) => (
            <button key={p.days} type="button" onClick={() => applyPreset(p.days)} className={cn(OPTION_BASE, "border-line bg-card text-ink hover:bg-card-2")}>
              {t(p.msg)}
            </button>
          ))}
        </div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {(["from", "to"] as const).map((key) => (
            <Field key={key} id={`${uid}-${key}`} label={t(key === "from" ? FILTER_MSG.dateFrom : FILTER_MSG.dateTo)}>
              <TextInput
                id={`${uid}-${key}`}
                type="date"
                value={draft[key]}
                onChange={(e) => setDate(key, e.target.value)}
                aria-invalid={dateError || undefined}
                aria-describedby={dateError ? errorId : undefined}
                className="w-full py-1"
              />
            </Field>
          ))}
        </div>
        {dateError && <p id={errorId} role="alert" className="mt-2 text-xs text-status-err">{t(FILTER_MSG.dateOrder)}</p>}
      </fieldset>
      {tabHasDecider(tab) && (
        <OptionGroup
          legend={t(FILTER_MSG.groupDecider)}
          values={facets?.deciders ?? []}
          selected={filters.by}
          caseInsensitive={false}
          hasUnset={false}
          format={(v) => deciderLabel(v) ?? v}
          onChange={(by) => onChange({ by })}
        />
      )}
      <div className="flex justify-end gap-2 border-t border-line pt-3">
        <Button variant="ghost" onClick={onClear}>{t(FILTER_MSG.clearAll)}</Button>
        <Button onClick={onClose}>{t(FILTER_MSG.done)}</Button>
      </div>
    </div>
  );
}
