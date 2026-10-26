/**
 * Danh sách phiếu duyệt — thuần trình bày (parity v2 `pages-next/Approvals.tsx`
 * ApprovalRowV2 + `components/composite/ApprovalCard.tsx`).
 *
 * Dữ liệu do trang `pages/Approvals.tsx` nạp qua TanStack Query; ở đây không gọi
 * API (rules.md §3.7). Mỗi dòng là một `<button>` để mở hộp quyết định — bấm
 * được bằng bàn phím, có `aria-label` nói rõ mở phiếu nào.
 */
import { CheckCircle2, Clock, XCircle } from "lucide-react";
import { Link } from "react-router-dom";
import { Badge } from "@/components/ui";
import { EscalatedBadge, ExternalContentBadge, QuorumProgress } from "@/components/approvals/GovernanceBadges";
import { approvalStatusLabel, egressBindingsOf, RISK_LABELS, type Approval } from "@/lib/approvalsApi";
import { fmtDateTime } from "@/lib/format";

/** Tiêu đề người đọc được: ưu tiên payload.title, rồi bước đã làm đẹp chữ. */
export function approvalTitle(approval: Approval): string {
  const fromPayload = approval.payload?.title;
  if (typeof fromPayload === "string" && fromPayload.trim()) return fromPayload;
  const step = approval.step_id || "";
  if (!step) return "Phiếu duyệt";
  return step.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}

function StatusIcon({ status }: { status: string }) {
  if (status === "approved") {
    return <CheckCircle2 className="h-4 w-4 shrink-0 text-status-ok" aria-hidden="true" />;
  }
  if (status === "rejected") {
    return <XCircle className="h-4 w-4 shrink-0 text-status-err" aria-hidden="true" />;
  }
  return <Clock className="h-4 w-4 shrink-0 text-status-warn" aria-hidden="true" />;
}

function ApprovalRow({ approval, onOpen }: { approval: Approval; onOpen: () => void }) {
  const title = approvalTitle(approval);
  const st = approvalStatusLabel(approval.status);
  const risk = approval.payload?.risk ? RISK_LABELS[approval.payload.risk] : undefined;
  const submittedBy = approval.payload?.submittedBy;
  // Cờ R-7 hiện ngay ở dòng danh sách để người duyệt thấy trước khi mở phiếu.
  const externalContent = egressBindingsOf(approval).some((b) => b.external_content);

  return (
    <li className="rounded-2xl border border-line bg-card shadow-[var(--shadow-card)] transition duration-200 hover:border-accent/35">
      <div className="flex flex-col gap-2 p-4 sm:flex-row sm:items-start sm:justify-between">
        <button
          type="button"
          onClick={onOpen}
          aria-label={`Mở phiếu duyệt: ${title}`}
          className="min-w-0 flex-1 rounded-xl text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          <span className="flex items-center gap-2">
            <StatusIcon status={String(approval.status)} />
            <span className="truncate font-semibold text-ink">{title}</span>
          </span>
          <span className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
            {risk && <Badge className={risk.cls}>{risk.text}</Badge>}
            {approval.escalated && <EscalatedBadge />}
            {externalContent && <ExternalContentBadge />}
            <QuorumProgress approvals={approval.approvals} required={approval.required} />
            {approval.approver_role && (
              <span>
                Người duyệt: <strong className="font-medium text-ink">{approval.approver_role}</strong>
              </span>
            )}
            {typeof submittedBy === "string" && submittedBy && <span>Người gửi: {submittedBy}</span>}
            <span>{fmtDateTime(approval.created_at)}</span>
          </span>
        </button>

        <div className="flex shrink-0 flex-col items-start gap-1.5 sm:items-end">
          <Badge className={st.cls}>{st.text}</Badge>
          {/* Điều hướng nội bộ qua <Link> (rules.md §3.7: cấm window.location). */}
          <Link
            to={`/runs/${approval.run_id}`}
            className="rounded text-xs text-accent hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            Xem ca làm →
          </Link>
        </div>
      </div>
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
    <ul className="flex flex-col gap-2" aria-label="Danh sách phiếu duyệt">
      {items.map((a) => (
        <ApprovalRow key={a.approval_id} approval={a} onOpen={() => onOpen(a)} />
      ))}
    </ul>
  );
}
