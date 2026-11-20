/**
 * Thanh lọc trang Phiếu duyệt (spec approvals-filter R-1…R-8, R-11): MỘT hàng = ô tìm mã ticket + nút
 * "Bộ lọc (n)"; bộ lọc đang bật hiện thành chip gỡ nhanh ở hàng dưới (không có chip ⇒ không có hàng).
 * Thuần trình bày: không lấy dữ liệu, không đụng URL — state + facets do trang/hook cấp, thay đổi đi
 * lên qua `onChange`. `filters.q` là giá trị đang gõ (người gọi tự debounce trước khi gọi API).
 */
import { useId, useState } from "react";
import { SlidersHorizontal, X } from "lucide-react";
import { SearchBox } from "@/components/SearchBox";
import { Button } from "@/components/ui";
import { ApprovalFilterPopover } from "@/components/approvals/ApprovalFilterPopover";
import { FILTER_MSG } from "@/components/approvals/ApprovalFilterBar.messages";
import { deciderLabel } from "@/lib/approvalDecider";
import {
  UNSET_TOKEN, activeFilterCount,
  type ApprovalFacets, type ApprovalFilters, type ApprovalTabId,
} from "@/lib/approvalFilters";
import { t } from "@/lib/i18n";

interface Chip {
  key: string;
  label: string;
  /** Phần bộ lọc đổi đi khi gỡ chip này. */
  patch: Partial<ApprovalFilters>;
}

/** `2026-11-17` → `17/11/2026`; chuỗi không đúng dạng giữ nguyên (không đoán). */
function displayDate(iso: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
  return m ? `${m[3]}/${m[2]}/${m[1]}` : iso;
}

function buildChips(f: ApprovalFilters): Chip[] {
  const valueLabel = (v: string) => (v === UNSET_TOKEN ? t(FILTER_MSG.unset) : v);
  const chips: Chip[] = [
    ...f.priority.map((v) => ({
      key: `priority:${v}`, label: t(FILTER_MSG.chipPriority, { value: valueLabel(v) }),
      patch: { priority: f.priority.filter((x) => x !== v) },
    })),
    ...f.project.map((v) => ({
      key: `project:${v}`, label: t(FILTER_MSG.chipProject, { value: valueLabel(v) }),
      patch: { project: f.project.filter((x) => x !== v) },
    })),
  ];
  if (f.from || f.to) {
    const label = f.from && f.to
      ? t(FILTER_MSG.chipDateRange, { from: displayDate(f.from), to: displayDate(f.to) })
      : f.from
        ? t(FILTER_MSG.chipDateFrom, { from: displayDate(f.from) })
        : t(FILTER_MSG.chipDateTo, { to: displayDate(f.to) });
    chips.push({ key: "date", label, patch: { from: "", to: "" } });
  }
  chips.push(...f.by.map((v) => ({
    key: `by:${v}`, label: t(FILTER_MSG.chipDecider, { value: deciderLabel(v) ?? v }),
    patch: { by: f.by.filter((x) => x !== v) },
  })));
  return chips;
}

export function ApprovalFilterBar({ tab, filters, facets, onChange, onClear }: {
  tab: ApprovalTabId;
  filters: ApprovalFilters;
  facets: ApprovalFacets | null | undefined;
  onChange: (patch: Partial<ApprovalFilters>) => void;
  onClear: () => void;
}) {
  const [open, setOpen] = useState(false);
  const uid = useId();
  const triggerId = `${uid}-trigger`;
  const popoverId = `${uid}-popover`;
  const count = activeFilterCount(filters);
  const chips = buildChips(filters);

  const focusTrigger = () => document.getElementById(triggerId)?.focus();
  const close = () => {
    setOpen(false);
    focusTrigger();
  };

  return (
    <div className="relative flex flex-col gap-3">
      <div className="flex flex-wrap items-end gap-3">
        <SearchBox
          className="min-w-0 flex-1 basis-60"
          label={t(FILTER_MSG.searchLabel)}
          hideLabel
          placeholder={t(FILTER_MSG.searchPlaceholder)}
          value={filters.q}
          onChange={(q) => onChange({ q })}
        />
        <Button
          id={triggerId}
          type="button"
          variant="ghost"
          aria-haspopup="dialog"
          aria-expanded={open}
          aria-controls={open ? popoverId : undefined}
          onClick={() => (open ? close() : setOpen(true))}
        >
          <SlidersHorizontal className="h-4 w-4" aria-hidden="true" />
          {count > 0 ? t(FILTER_MSG.triggerCount, { count }) : t(FILTER_MSG.trigger)}
        </Button>
      </div>
      {chips.length > 0 && (
        <ul aria-label={t(FILTER_MSG.activeRegion)} className="flex flex-wrap items-center gap-2">
          {chips.map((c) => {
            const remove = t(FILTER_MSG.chipRemove, { label: c.label });
            return (
              <li key={c.key}>
                <button
                  type="button"
                  aria-label={remove}
                  title={remove}
                  onClick={() => {
                    onChange(c.patch);
                    focusTrigger();
                  }}
                  className="inline-flex items-center gap-1 rounded-full bg-status-info-bg px-2.5 py-1 text-xs font-semibold text-status-info transition hover:opacity-90 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                >
                  {c.label}
                  <X className="h-3 w-3" aria-hidden="true" />
                </button>
              </li>
            );
          })}
          <li>
            <button
              type="button"
              onClick={() => {
                onClear();
                focusTrigger();
              }}
              className="rounded px-1 text-xs font-semibold text-accent hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            >
              {t(FILTER_MSG.clearAll)}
            </button>
          </li>
        </ul>
      )}
      {open && (
        <ApprovalFilterPopover
          id={popoverId}
          tab={tab}
          filters={filters}
          facets={facets}
          onChange={onChange}
          onClear={onClear}
          onClose={close}
        />
      )}
    </div>
  );
}
