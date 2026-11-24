/**
 * Lọc trạng thái trong tab "Tất cả" (spec approvals-pagination-expiry R-6): Đã duyệt / Đã từ chối /
 * Đã huỷ. Phiếu Đã huỷ (hết hạn duyệt hoặc ca làm đã kết thúc) chỉ nằm ở tab này. Không chọn gì =
 * mọi trạng thái. Nút bật/tắt dùng `aria-pressed` (cùng mẫu với nút nhóm ở `ValuePanel`).
 */
import { approvalStatusLabel } from "@/lib/approvalsApi";
import { APPROVAL_STATE_FILTERS, type ApprovalStateFilter } from "@/lib/approvalsPageApi";
import { cn } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  group: { id: "work.approvals.state-filter.group", defaultMessage: "Lọc theo trạng thái", description: "aria-label nhóm nút lọc trạng thái trong tab Tất cả" },
});

export function ApprovalStateFilterBar({ value, onChange }: {
  value: readonly ApprovalStateFilter[];
  onChange: (next: ApprovalStateFilter[]) => void;
}) {
  const toggle = (s: ApprovalStateFilter) =>
    onChange(value.includes(s) ? value.filter((x) => x !== s) : [...value, s]);
  return (
    <div role="group" aria-label={t(MSG.group)} className="flex flex-wrap gap-1.5">
      {APPROVAL_STATE_FILTERS.map((s) => {
        const on = value.includes(s);
        return (
          <button
            key={s}
            type="button"
            aria-pressed={on}
            onClick={() => toggle(s)}
            className={cn(
              "rounded-lg border px-3 py-1.5 text-sm font-medium transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
              on ? "border-accent/35 bg-accent/10 text-accent" : "border-line bg-card text-muted hover:text-ink",
            )}
          >
            {approvalStatusLabel(s).text}
          </button>
        );
      })}
    </div>
  );
}
