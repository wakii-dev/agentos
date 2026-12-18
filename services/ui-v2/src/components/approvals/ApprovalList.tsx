/**
 * Danh sách phiếu duyệt — thuần trình bày (parity v2 `pages-next/Approvals.tsx`
 * ApprovalRowV2 + `components/composite/ApprovalCard.tsx`).
 *
 * Dữ liệu do trang `pages/Approvals.tsx` nạp qua TanStack Query. Ngoại lệ duy nhất: phiếu
 * không tự có tiêu đề thì `useApprovalTitle` đọc tên quy trình của ca làm (typed `api` +
 * TanStack Query — rules.md §3.7). Mỗi dòng là một `<button>` để mở hộp quyết định — bấm
 * được bằng bàn phím, có `aria-label` nói rõ mở phiếu nào.
 */
import { Ban, CheckCircle2, Clock, XCircle } from "lucide-react";
import { TicketPriorityIcon, hasPriorityIcon } from "@/components/approvals/TicketPriorityIcon";
import { Link } from "react-router-dom";
import { Badge } from "@/components/ui";
import { defineMessages, t, tNode } from "@/lib/i18n";
import { EscalatedBadge, ExternalContentBadge, QuorumProgress } from "@/components/approvals/GovernanceBadges";
import { useApprovalTitle } from "@/components/approvals/useApprovalTitle";
import { approvalStepLabelOf } from "@/lib/approvalStepLabel";
import { TicketScanBlockAction } from "@/components/approvals/TicketScanBlockAction";
import { approvalStatusLabel, egressBindingsOf, riskLabel, shownAtOf, type Approval } from "@/lib/approvalsApi";
import { ticketLineOf, ticketViewOf } from "@/lib/approvalTicketView";
import { mailOpenTitleOf, mailViewOf } from "@/lib/approvalMailView";
import { ApprovalMailLines } from "@/components/approvals/ApprovalMailLines";
import { isWaitingForActor } from "@/lib/approvalActorReadiness";
import { cn, fmtDateTime } from "@/lib/format";
import { deciderLabel, isApprovalDecided } from "@/lib/approvalDecider";
import { RoleName } from "@/components/admin/RoleName";
import { ApprovalExpiryNote, isExpiringSoon } from "@/components/approvals/ApprovalExpiryNote";

const MSG = defineMessages({
  open: { id: "work.approvals.list.open", defaultMessage: "Mở phiếu duyệt: {title}", description: "aria-label nút mở một phiếu duyệt; {title} = tiêu đề phiếu" },
  approver: { id: "work.approvals.list.approver", defaultMessage: "Người duyệt: <b>{role}</b>", description: "Vai trò người duyệt của phiếu; {role} in đậm qua thẻ <b>" },
  approvedBy: { id: "work.approvals.list.approved-by", defaultMessage: "Đã duyệt bởi <b>{name}</b>", description: "Người đã duyệt phiếu; {name} = tên tài khoản người duyệt, in đậm qua thẻ <b>" },
  rejectedBy: { id: "work.approvals.list.rejected-by", defaultMessage: "Từ chối bởi <b>{name}</b>", description: "Người đã từ chối phiếu; {name} = tên tài khoản người từ chối, in đậm qua thẻ <b>" },
  submittedBy: { id: "work.approvals.list.submitted-by", defaultMessage: "Người gửi: {name}", description: "Người gửi phiếu; {name} = tên người gửi" },
  monitor: { id: "work.approvals.list.monitor", defaultMessage: "Monitor hiện tại trên ticket: {name}", description: "Tài khoản Monitor đang gắn trên ticket lúc tạo phiếu (khác ô «Monitor sẽ ghi» của phiếu, #3287); {name} = tài khoản" },
  viewRun: { id: "work.approvals.list.view-run", defaultMessage: "Xem ca làm →", description: "Liên kết tới ca làm của phiếu" },
  list: { id: "work.approvals.list.aria", defaultMessage: "Danh sách phiếu duyệt", description: "aria-label danh sách phiếu duyệt" },
  viewOnly: { id: "work.approvals.list.view-only", defaultMessage: "Chỉ xem", description: "Huy hiệu phiếu anh chị thấy nhưng không phải người duyệt (can_decide=false)" },
  waitingPat: { id: "work.approvals.list.waiting-pat", defaultMessage: "Chờ người phụ trách đăng ký PAT", description: "Huy hiệu vàng: người đứng tên các lần ghi (vd Monitor) chưa có PAT nên chưa duyệt được (#2156)" },
});

function StatusIcon({ status }: { status: string }) {
  if (status === "approved") {
    return <CheckCircle2 className="h-4 w-4 shrink-0 text-status-ok" aria-hidden="true" />;
  }
  if (status === "rejected") {
    return <XCircle className="h-4 w-4 shrink-0 text-status-err" aria-hidden="true" />;
  }
  if (status === "cancelled") {  // #2111: ca làm đã kết thúc, phiếu không còn quyết định được
    return <Ban className="h-4 w-4 shrink-0 text-muted" aria-hidden="true" />;
  }
  return <Clock className="h-4 w-4 shrink-0 text-status-warn" aria-hidden="true" />;
}

function ApprovalRow({ approval, onOpen }: { approval: Approval; onOpen: () => void }) {
  const title = useApprovalTitle(approval);
  // #3287 R-8: tiêu đề là tên quy trình ⇒ tên bước (server ghi) cho biết phiếu thuộc bước nào.
  const stepLabel = approvalStepLabelOf(approval, title);
  // Tiêu đề ticket (Jira) để người duyệt biết phiếu nói về ticket nào ngay trên danh sách;
  // mức ưu tiên đứng đầu dòng (#2151) để thấy độ gấp trước khi mở phiếu.
  const ticket = ticketViewOf(approval);
  const ticketLine = ticketLineOf(ticket);
  // Phiếu gửi thư (approval-mail-row-reject-note R-2): hai dòng Tiêu đề / To thay dòng phụ "Tới … · tiêu đề"
  // và bỏ người duyệt / người gửi / giờ khi còn chờ; phiếu khác ⇒ null, không đổi gì.
  const mail = mailViewOf(approval);
  const st = approvalStatusLabel(approval.status);
  const risk = riskLabel(approval.payload?.risk);
  const submittedBy = approval.payload?.submittedBy;
  // Phiếu đã có quyết định: hiện đúng người đã quyết định thay cho vai trò bắt buộc.
  const decider = isApprovalDecided(approval.status) ? deciderLabel(approval.decided_by) : null;
  const decidedBy = decider ? tNode(approval.status === "rejected" ? MSG.rejectedBy : MSG.approvedBy, {
    name: decider,
    b: (chunks) => <strong className="font-medium text-ink">{chunks}</strong>,
  }) : null;
  // Cờ R-7 hiện ngay ở dòng danh sách để người duyệt thấy trước khi mở phiếu.
  const externalContent = egressBindingsOf(approval).some((b) => b.external_content);
  // #2156: người phụ trách chưa có PAT ⇒ dòng tô vàng (token status-warn) + huy hiệu.
  const waitingPat = isWaitingForActor(approval);
  // approvals-pagination-expiry R-4: còn dưới 24 giờ tới hạn ⇒ tô vàng (server đã đưa lên đầu).
  const expiring = isExpiringSoon(approval);
  const warn = waitingPat || expiring;

  return (
    <li
      data-waiting-pat={waitingPat ? "true" : undefined}
      data-expiring={expiring ? "true" : undefined}
      className={cn(
        "rounded-2xl border shadow-[var(--shadow-card)] transition duration-200 hover:border-accent/35",
        warn ? "border-status-warn bg-status-warn-bg" : "border-line bg-card",
      )}
    >
      <div className="flex flex-col gap-2 p-4 sm:flex-row sm:items-start sm:justify-between">
        <button
          type="button"
          onClick={onOpen}
          aria-label={t(MSG.open, { title: mail ? mailOpenTitleOf(mail, title) : title })}
          className="min-w-0 flex-1 rounded-xl text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          <span className="flex items-center gap-2">
            {/* #2152: phiếu có mức ưu tiên ⇒ icon ưu tiên thay icon trạng thái (trạng thái vẫn ở badge bên phải). */}
            {hasPriorityIcon(ticket?.priority)
              ? <TicketPriorityIcon priority={ticket?.priority} />
              : <StatusIcon status={String(approval.status)} />}
            <span className="truncate font-semibold text-ink" data-i18n="user-content">{title}</span>
          </span>
          {stepLabel && !mail && (
            <span className="mt-0.5 block truncate text-xs text-muted" data-i18n="user-content" data-testid="approval-step-label">
              {stepLabel}
            </span>
          )}
          {ticketLine && ticketLine !== title && (
            <span className="mt-1 block truncate text-sm text-ink" data-i18n="user-content">{ticketLine}</span>
          )}
          {mail && <ApprovalMailLines approval={approval} view={mail} decidedBy={decidedBy} />}
          {ticket?.monitor && (
            <span className="mt-0.5 block truncate text-xs text-muted" data-i18n="user-content">
              {t(MSG.monitor, { name: ticket.monitor })}
            </span>
          )}
          {!mail && (
            <span className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
              {risk && <Badge className={risk.cls}>{risk.text}</Badge>}
              {approval.escalated && <EscalatedBadge />}
              {externalContent && <ExternalContentBadge />}
              <QuorumProgress approvals={approval.approvals} required={approval.required} />
              {decidedBy ? (
                <span>{decidedBy}</span>
              ) : approval.approver_role && (
                <span>
                  {tNode(MSG.approver, {
                    role: <RoleName code={approval.approver_role} />,
                    b: (chunks) => <strong className="font-medium text-ink">{chunks}</strong>,
                  })}
                </span>
              )}
              {typeof submittedBy === "string" && submittedBy && <span>{t(MSG.submittedBy, { name: submittedBy })}</span>}
              <span>{fmtDateTime(shownAtOf(approval))}</span>
              <ApprovalExpiryNote approval={approval} />
            </span>
          )}
        </button>

        <div className="flex shrink-0 flex-col items-start gap-1.5 sm:items-end">
          <Badge className={st.cls}>{st.text}</Badge>
          {waitingPat && (
            <Badge className="bg-status-warn-bg text-status-warn">{t(MSG.waitingPat)}</Badge>
          )}
          {approval.can_decide === false && (
            <Badge className="bg-line-soft text-muted">{t(MSG.viewOnly)}</Badge>
          )}
          {/* Điều hướng nội bộ qua <Link> (rules.md §3.7: cấm window.location). */}
          <Link
            to={`/runs/${approval.run_id}`}
            className="rounded text-xs text-accent hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            {t(MSG.viewRun)}
          </Link>
        </div>
      </div>
      {/* Chặn quét lại của ticket (spec approvals-rejected-block-failed-runs R-2) — ngoài <button> mở phiếu. */}
      {approval.scan_block && (
        <div className="flex flex-wrap items-center gap-2 border-t border-line px-4 py-2.5">
          <TicketScanBlockAction approval={approval} />
        </div>
      )}
    </li>
  );
}

export function ApprovalList({
  items,
  onOpen,
}: {
  items: Approval[];
  onOpen: (approval: Approval) => void;
}) {
  return (
    <ul className="flex flex-col gap-2" aria-label={t(MSG.list)}>
      {items.map((a) => (
        <ApprovalRow key={a.approval_id} approval={a} onOpen={() => onOpen(a)} />
      ))}
    </ul>
  );
}
