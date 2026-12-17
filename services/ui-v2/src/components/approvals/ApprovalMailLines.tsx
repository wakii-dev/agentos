/**
 * Phần riêng của dòng phiếu GỬI THƯ ngoài danh sách (spec approval-mail-row-reject-note R-2, R-3):
 * dòng `Tiêu đề: …`, dòng `To: a, b`, rồi (chỉ khi phiếu đã duyệt / đã từ chối) dòng người quyết định
 * + giờ, và (chỉ khi phiếu thật sự có) hàng cảnh báo. Không có gì để hiện thì KHÔNG vẽ hàng đó, nên
 * phiếu thư chờ duyệt thường chỉ có đúng hai dòng này dưới tiêu đề. Mỗi dòng bị cắt bằng dấu «…».
 *
 * Nằm trong `<button>` mở phiếu của `ApprovalList` (cùng chỗ với dòng ticket), thuần trình bày.
 */
import type { ReactNode } from "react";
import { Badge } from "@/components/ui";
import { EscalatedBadge, ExternalContentBadge, QuorumProgress } from "@/components/approvals/GovernanceBadges";
import { ApprovalExpiryNote, isExpiringSoon } from "@/components/approvals/ApprovalExpiryNote";
import { MAIL_LINE_MSG, type MailView } from "@/lib/approvalMailView";
import { egressBindingsOf, riskLabel, shownAtOf, type Approval } from "@/lib/approvalsApi";
import { isApprovalDecided } from "@/lib/approvalDecider";
import { fmtDateTime } from "@/lib/format";
import { t } from "@/lib/i18n";

const LINE = "mt-1 block truncate text-sm text-ink";

function Line({ label, testId, children }: { label: string; testId: string; children: ReactNode }) {
  return (
    <span className={LINE} data-testid={testId}>
      <span className="text-muted">{label}:</span>{" "}
      {children}
    </span>
  );
}

export function ApprovalMailLines({ approval, view, decidedBy }: {
  approval: Approval;
  view: MailView;
  /** Câu "Đã duyệt bởi X" / "Từ chối bởi X" (đã dựng ở `ApprovalList`); `null` khi chưa biết ai quyết định. */
  decidedBy: ReactNode;
}) {
  const missing = <span className="text-muted">{t(MAIL_LINE_MSG.missing)}</span>;
  const risk = riskLabel(approval.payload?.risk);
  const escalated = approval.escalated === true;
  const externalContent = egressBindingsOf(approval).some((b) => b.external_content);
  const quorum = (approval.required ?? 1) > 1;
  const expiry = isExpiringSoon(approval) || (approval.status === "cancelled" && !!approval.cancel_reason);
  const hasWarnings = !!risk || escalated || externalContent || quorum || expiry;
  const decided = isApprovalDecided(approval.status);

  return (
    <>
      <Line label={t(MAIL_LINE_MSG.subject)} testId="mail-subject-line">
        {view.subject !== null ? <span data-i18n="user-content">{view.subject}</span> : missing}
      </Line>
      <Line label={t(MAIL_LINE_MSG.to)} testId="mail-to-line">
        {view.to.length > 0 ? <span data-i18n="user-content">{view.to.join(", ")}</span> : missing}
      </Line>
      {decided && (
        <span className="mt-1 block truncate text-xs text-muted" data-testid="mail-decided-line">
          {decidedBy}
          {decidedBy && " · "}
          {fmtDateTime(shownAtOf(approval))}
        </span>
      )}
      {hasWarnings && (
        <span className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted" data-testid="mail-warnings">
          {risk && <Badge className={risk.cls}>{risk.text}</Badge>}
          {escalated && <EscalatedBadge />}
          {externalContent && <ExternalContentBadge />}
          <QuorumProgress approvals={approval.approvals} required={approval.required} />
          <ApprovalExpiryNote approval={approval} />
        </span>
      )}
    </>
  );
}
