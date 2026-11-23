/**
 * Hàng chip bộ lọc đang bật (spec approvals-filter-v2 R-1(g), AD-3, AD-9): mỗi giá trị một chip có ✕ gỡ
 * riêng bằng một cú bấm. Không có chip ⇒ không render hàng; KHÔNG có "Xoá tất cả" (chỉ MỘT nút Xoá lọc ở
 * thanh). Ô tìm `q` không tạo chip. Thuần trình bày — gỡ chip = `onChange(chip.patch)`.
 */
import { X } from "lucide-react";
import { FILTER_MSG } from "@/components/approvals/ApprovalFilterBar.messages";
import { deciderLabel } from "@/lib/approvalDecider";
import {
  UNSET_TOKEN, displayDate, tabHasDecider,
  type ApprovalFilters, type ApprovalTabId,
} from "@/lib/approvalFilters";
import { t } from "@/lib/i18n";

/** Nhóm lọc của chip — để thanh trả focus về đúng nút nhóm sau khi gỡ. */
export type FilterGroup = "priority" | "project" | "date" | "decider";

interface Chip {
  key: string;
  group: FilterGroup;
  label: string;
  /** Phần bộ lọc đổi đi khi gỡ chip này. */
  patch: Partial<ApprovalFilters>;
}

/** `Ngày tạo: 01/11/2026 – 07/11/2026` (một đầu: từ … / đến …); rỗng cả hai ⇒ null. Dùng cho chip lẫn tooltip nút. */
export function dateRangeLabel(f: Pick<ApprovalFilters, "from" | "to">): string | null {
  if (f.from && f.to) return t(FILTER_MSG.chipDateRange, { from: displayDate(f.from), to: displayDate(f.to) });
  if (f.from) return t(FILTER_MSG.chipDateFrom, { from: displayDate(f.from) });
  if (f.to) return t(FILTER_MSG.chipDateTo, { to: displayDate(f.to) });
  return null;
}

export function buildChips(f: ApprovalFilters, tab: ApprovalTabId): Chip[] {
  const valueLabel = (v: string) => (v === UNSET_TOKEN ? t(FILTER_MSG.unset) : v);
  const chips: Chip[] = [
    ...f.priority.map((v) => ({
      key: `priority:${v}`, group: "priority" as const, label: t(FILTER_MSG.chipPriority, { value: valueLabel(v) }),
      patch: { priority: f.priority.filter((x) => x !== v) },
    })),
    ...f.project.map((v) => ({
      key: `project:${v}`, group: "project" as const, label: t(FILTER_MSG.chipProject, { value: valueLabel(v) }),
      patch: { project: f.project.filter((x) => x !== v) },
    })),
  ];
  const date = dateRangeLabel(f);
  if (date) chips.push({ key: "date", group: "date", label: date, patch: { from: "", to: "" } });
  if (tabHasDecider(tab)) {
    chips.push(...f.by.map((v) => ({
      key: `by:${v}`, group: "decider" as const, label: t(FILTER_MSG.chipDecider, { value: deciderLabel(v) ?? v }),
      patch: { by: f.by.filter((x) => x !== v) },
    })));
  }
  return chips;
}

export function ApprovalFilterChips({ tab, filters, onChange, onRemoved }: {
  tab: ApprovalTabId;
  filters: ApprovalFilters;
  onChange: (patch: Partial<ApprovalFilters>) => void;
  /** Gọi sau khi gỡ một chip, kèm nhóm của nó (thanh dùng để trả focus). */
  onRemoved: (group: FilterGroup) => void;
}) {
  const chips = buildChips(filters, tab);
  if (chips.length === 0) return null;
  return (
    <ul aria-label={t(FILTER_MSG.activeRegion)} className="m-0 flex list-none flex-wrap items-center gap-2 p-0">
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
                onRemoved(c.group);
              }}
              className="inline-flex items-center gap-1 rounded-full bg-status-info-bg px-2.5 py-1 text-xs font-semibold text-status-info transition hover:opacity-90 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            >
              {c.label}
              <X className="h-3 w-3" aria-hidden="true" />
            </button>
          </li>
        );
      })}
    </ul>
  );
}
