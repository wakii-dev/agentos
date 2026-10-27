/**
 * Hộp quyết định một phiếu duyệt (parity v2 `components/approvals/ApprovalDetailSheet.tsx`).
 *
 * Dùng lại `components/sessions/Modal` — overlay DUY NHẤT của ui-v2 đã có
 * focus-trap + Esc + `aria-modal` (rules.md §3.7 P1); không dựng overlay thứ hai.
 *
 * Luật nghiệp vụ giữ từ v2 (ADR-0002): mỗi quyết định PHẢI kèm cặp
 * `{reason_category, reason_note}`, ghi chú tối thiểu `REASON_NOTE_MIN` ký tự —
 * một phiếu bị từ chối mà không nói rõ vì sao là không truy vết được.
 *
 * Lỗi của lần quyết định hiện NGAY TRONG hộp này (chỗ người dùng vừa bấm), đặc
 * biệt là 403 "tự duyệt việc của mình" — lời do backend viết, FE không diễn giải lại.
 */
import { useEffect, useState } from "react";
import { Modal } from "@/components/sessions/Modal";
import { Badge, Button, ErrorNote, Field } from "@/components/ui";
import { EgressBindingsPanel } from "@/components/approvals/EgressBindingsPanel";
import { EscalatedBadge, QuorumProgress } from "@/components/approvals/GovernanceBadges";
import { useApprovalTitle } from "@/components/approvals/useApprovalTitle";
import {
  REASON_CATEGORIES,
  REASON_CATEGORY_LABELS,
  REASON_NOTE_MIN,
  RISK_LABELS,
  approvalStatusLabel,
  type Approval,
  type ReasonCategory,
} from "@/lib/approvalsApi";
import { fmtDateTime } from "@/lib/format";

export function ApprovalDecisionDialog({
  approval,
  onClose,
  onDecide,
  deciding = false,
  errorMessage,
}: {
  approval: Approval | null;
  onClose: () => void;
  onDecide: (status: "approved" | "rejected", category: ReasonCategory, note: string) => void;
  deciding?: boolean;
  errorMessage?: string;
}) {
  const [category, setCategory] = useState<ReasonCategory | "">("");
  const [note, setNote] = useState("");
  const [showValidation, setShowValidation] = useState(false);
  const title = useApprovalTitle(approval);

  // Mở phiếu khác ⇒ xoá form cũ: giữ lý do của phiếu trước là một đường ghi sai
  // lý do cho phiếu sau.
  useEffect(() => {
    setCategory("");
    setNote("");
    setShowValidation(false);
  }, [approval?.approval_id]);

  if (!approval) return null;

  const noteValid = note.trim().length >= REASON_NOTE_MIN;
  const categoryValid = category !== "";
  const settled = approval.status === "approved" || approval.status === "rejected";
  const st = approvalStatusLabel(approval.status);
  const risk = approval.payload?.risk ? RISK_LABELS[approval.payload.risk] : undefined;

  function decide(status: "approved" | "rejected") {
    if (deciding) return;
    if (!categoryValid || !noteValid) {
      setShowValidation(true);
      return;
    }
    onDecide(status, category as ReasonCategory, note.trim());
  }

  return (
    <Modal open onClose={onClose} size="lg" title={title}>
      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
          <Badge className={st.cls}>{st.text}</Badge>
          {risk && <Badge className={risk.cls}>{risk.text}</Badge>}
          {approval.escalated && <EscalatedBadge />}
          <QuorumProgress approvals={approval.approvals} required={approval.required} />
          <span>Ca làm: {approval.run_id}</span>
          <span>Tạo lúc {fmtDateTime(approval.created_at)}</span>
          {approval.amount != null && (
            <span>
              Số tiền:{" "}
              <strong className="font-medium text-ink">{approval.amount.toLocaleString("vi-VN")} ₫</strong>
            </span>
          )}
        </div>

        {/* Tóm tắt đã làm tiêu đề (phiếu không có `title`) ⇒ không lặp lại lần hai. */}
        {approval.payload?.summary && approval.payload.summary.trim() !== title && (
          <p className="rounded-xl bg-card-2 px-4 py-3 text-sm leading-6 text-ink">
            {approval.payload.summary}
          </p>
        )}
        {approval.payload?.why && (
          <section>
            <h3 className="mb-1 text-sm font-semibold text-ink">Vì sao cần duyệt</h3>
            <p className="text-sm leading-6 text-muted">{approval.payload.why}</p>
          </section>
        )}
        {approval.payload?.ai_summary?.text && (
          <section className="rounded-xl border border-line bg-card-2 px-4 py-3">
            <h3 className="mb-1 text-sm font-semibold text-ink">
              AI tóm tắt (không thay quyết định của bạn)
            </h3>
            <p className="text-sm leading-6 text-muted">{approval.payload.ai_summary.text}</p>
          </section>
        )}

        <EgressBindingsPanel approval={approval} />

        {settled && (
          <p className="rounded-xl bg-status-info-bg px-4 py-3 text-sm text-status-info" role="status">
            Phiếu đã {st.text.toLowerCase()}
            {approval.decided_by ? ` bởi ${approval.decided_by}` : ""}
            {approval.decided_at ? ` lúc ${fmtDateTime(approval.decided_at)}` : ""}.
            {approval.comment ? ` Ghi chú: ${approval.comment}` : ""}
          </p>
        )}

        {!settled && (
          <section className="flex flex-col gap-3 border-t border-line pt-4">
            <Field label="Nhóm lý do" id="approval-reason-category">
              <select
                id="approval-reason-category"
                required
                aria-required="true"
                value={category}
                onChange={(e) => setCategory(e.target.value as ReasonCategory)}
                className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
              >
                <option value="">— Chọn nhóm lý do —</option>
                {REASON_CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {REASON_CATEGORY_LABELS[c]}
                  </option>
                ))}
              </select>
            </Field>
            {showValidation && !categoryValid && (
              <p className="text-xs text-status-err" role="alert">
                Hãy chọn nhóm lý do.
              </p>
            )}

            <Field
              label="Ghi chú lý do"
              id="approval-reason-note"
              hint={`Đã nhập ${note.trim().length}/${REASON_NOTE_MIN} ký tự tối thiểu.`}
            >
              <textarea
                id="approval-reason-note"
                required
                aria-required="true"
                aria-invalid={showValidation && !noteValid}
                value={note}
                onChange={(e) => setNote(e.target.value)}
                rows={3}
                className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink placeholder:text-muted focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
                placeholder="Nói rõ căn cứ quyết định để người sau tra lại được."
              />
            </Field>
            {showValidation && !noteValid && (
              <p className="text-xs text-status-err" role="alert">
                Ghi chú cần ít nhất {REASON_NOTE_MIN} ký tự.
              </p>
            )}
          </section>
        )}

        {errorMessage && <ErrorNote message={errorMessage} />}

        {!settled && (
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line pt-4">
            <Button variant="danger" disabled={deciding} onClick={() => decide("rejected")}>
              Từ chối
            </Button>
            <Button disabled={deciding} onClick={() => decide("approved")}>
              {deciding ? "Đang gửi…" : "Đồng ý duyệt"}
            </Button>
          </div>
        )}
      </div>
    </Modal>
  );
}
