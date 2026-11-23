/**
 * Nội dung menu "Sắp xếp" (spec approvals-filter-v2 R-5): hai lựa chọn (radio) + một dòng chú thích khoá
 * sắp theo tab. Đổi lựa chọn ⇒ `onChange` ngay (một lần gọi list); menu giữ mở như các menu khác.
 */
import { useId } from "react";
import { FILTER_MSG } from "@/components/approvals/ApprovalFilterBar.messages";
import type { ApprovalSort, ApprovalTabId } from "@/lib/approvalFilters";
import { cn } from "@/lib/format";
import { t } from "@/lib/i18n";

const OPTIONS = [
  { id: "newest", msg: FILTER_MSG.sortNewest },
  { id: "oldest", msg: FILTER_MSG.sortOldest },
] as const;

/** Khoá sắp theo tab (khớp khoá của server: phiếu đã quyết định theo ngày duyệt, còn lại theo ngày đưa ra). */
function hintFor(tab: ApprovalTabId) {
  if (tab === "pending") return FILTER_MSG.sortHintPending;
  return tab === "all" ? FILTER_MSG.sortHintAll : FILTER_MSG.sortHintDecided;
}

export function sortLabel(sort: ApprovalSort): string {
  return t(sort === "oldest" ? FILTER_MSG.sortOldest : FILTER_MSG.sortNewest);
}

export function ApprovalSortMenu({ tab, sort, onChange }: {
  tab: ApprovalTabId;
  sort: ApprovalSort;
  onChange: (next: ApprovalSort) => void;
}) {
  const name = useId();
  return (
    <>
      <fieldset className="m-0 flex min-w-0 flex-col gap-1 border-0 p-0">
        <legend className="sr-only">{t(FILTER_MSG.sortMenu)}</legend>
        {OPTIONS.map((o) => (
          <label
            key={o.id}
            className={cn(
              "flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-sm transition hover:bg-card-2",
              sort === o.id ? "bg-accent/10 font-semibold text-accent" : "text-ink",
            )}
          >
            <input
              type="radio"
              name={name}
              className="h-4 w-4 accent-accent"
              checked={sort === o.id}
              onChange={() => onChange(o.id)}
            />
            {t(o.msg)}
          </label>
        ))}
      </fieldset>
      <p className="text-xs text-muted">{t(hintFor(tab))}</p>
    </>
  );
}
