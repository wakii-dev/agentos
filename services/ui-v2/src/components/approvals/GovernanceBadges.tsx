/**
 * Hai dấu hiệu quản trị của một phiếu duyệt (parity v2 `components/approvals/GovernanceBadges.tsx`):
 *   • {@link QuorumProgress} — "đã 1/2 người duyệt" khi phiếu cần nhiều người.
 *   • {@link EscalatedBadge} — phiếu vượt ngưỡng số tiền ⇒ cấp cao phải xem.
 *
 * Thuần trình bày, chỉ semantic token (rules.md §3.7). Lý do tách file: cả dòng
 * danh sách và hộp quyết định đều hiện hai dấu hiệu này — một nguồn, không lệch.
 */
import { ShieldAlert, Users } from "lucide-react";
import { cn } from "@/lib/format";

/**
 * Trả `null` khi quorum tầm thường (`required ≤ 1`) để phiếu một-người-duyệt trông
 * y như trước — không thêm nhiễu thị giác.
 */
export function QuorumProgress({
  approvals,
  required,
  className,
}: {
  approvals?: number;
  required?: number;
  className?: string;
}) {
  const need = required ?? 1;
  if (need <= 1) return null;
  const got = approvals ?? 0;
  return (
    <span className={cn("inline-flex items-center gap-1 text-xs font-medium text-muted", className)}>
      <Users className="h-3 w-3" aria-hidden="true" />
      Đã {got}/{need} người duyệt
    </span>
  );
}

/** Nhãn "Vượt ngưỡng" — caller chỉ render khi `escalated` là true. */
export function EscalatedBadge({ className }: { className?: string }) {
  const tip = "Số tiền vượt ngưỡng nên phiếu cần người duyệt cấp cao hơn.";
  return (
    <span
      title={tip}
      aria-label={`Vượt ngưỡng: ${tip}`}
      className={cn(
        "inline-flex items-center gap-1 rounded-full bg-status-warn-bg px-2 py-0.5 text-xs font-semibold text-status-warn",
        className,
      )}
    >
      <ShieldAlert className="h-3 w-3" aria-hidden="true" />
      Vượt ngưỡng
    </span>
  );
}
