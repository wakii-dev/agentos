/**
 * Hạn duyệt trên dòng phiếu (spec approvals-pagination-expiry R-3 / R-4).
 *
 * - Phiếu chờ còn dưới 24 giờ (`expiring_soon`): "Còn X giờ, quá hạn phiếu sẽ tự huỷ" — dòng phiếu
 *   tô vàng (token status-warn) ở `ApprovalList`.
 * - Phiếu Đã huỷ: lý do — hết hạn duyệt (quá 7 ngày) hay ca làm đã kết thúc.
 */
import { defineMessages, t } from "@/lib/i18n";
import { hoursLeft, type ApprovalWithExpiry } from "@/lib/approvalsPageApi";

const MSG = defineMessages({
  expiring: {
    id: "work.approvals.expiry.expiring",
    defaultMessage: "{hours, plural, =0 {Sắp hết hạn, quá hạn phiếu sẽ tự huỷ} other {Còn # giờ, quá hạn phiếu sẽ tự huỷ}}",
    description: "Phiếu chờ sắp hết hạn duyệt; {hours} = số giờ còn lại",
  },
  expired: {
    id: "work.approvals.expiry.cancel-expired",
    defaultMessage: "Hết hạn duyệt (quá 7 ngày)",
    description: "Lý do phiếu Đã huỷ: không ai duyệt trước hạn",
  },
  runEnded: {
    id: "work.approvals.expiry.cancel-run-ended",
    defaultMessage: "Ca làm đã kết thúc",
    description: "Lý do phiếu Đã huỷ: ca làm của phiếu đã kết thúc trước khi có quyết định",
  },
});

/** Phiếu có cần tô vàng vì sắp hết hạn không. */
export function isExpiringSoon(approval: ApprovalWithExpiry): boolean {
  return approval.status === "pending" && approval.expiring_soon === true;
}

export function ApprovalExpiryNote({ approval }: { approval: ApprovalWithExpiry }) {
  if (isExpiringSoon(approval)) {
    return (
      <span className="font-medium text-status-warn" data-testid="approval-expiring">
        {t(MSG.expiring, { hours: hoursLeft(approval) ?? 0 })}
      </span>
    );
  }
  if (approval.status === "cancelled" && approval.cancel_reason) {
    return (
      <span data-testid="approval-cancel-reason">
        {t(approval.cancel_reason === "expired" ? MSG.expired : MSG.runEnded)}
      </span>
    );
  }
  return null;
}
