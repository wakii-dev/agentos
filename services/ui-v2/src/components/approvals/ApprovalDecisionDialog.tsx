/**
 * Hộp quyết định một phiếu duyệt (parity v2 `components/approvals/ApprovalDetailSheet.tsx`).
 *
 * Dùng lại `components/sessions/Modal` — overlay DUY NHẤT của ui-v2 đã có
 * focus-trap + Esc + `aria-modal` (rules.md §3.7 P1); không dựng overlay thứ hai.
 *
 * Ghi chú (ADR-0104, thay phần nhóm lý do + ghi chú bắt buộc khi Đồng ý của ADR-0002): không
 * còn ô "Nhóm lý do"; Đồng ý không cần ghi chú; Từ chối PHẢI có ghi chú ≥ `REASON_NOTE_MIN` ký
 * tự — một phiếu bị từ chối mà không nói rõ vì sao là không truy vết được. Ghi chú chỉ lưu ở
 * nhật ký duyệt, không đăng lên Jira (nói rõ ngay trên ô).
 *
 * Lỗi của lần quyết định hiện NGAY TRONG hộp này (chỗ người dùng vừa bấm), đặc
 * biệt là 403 "tự duyệt việc của mình" — lời do backend viết, FE không diễn giải lại.
 *
 * Sửa trước khi duyệt (access-request-chat-self-service R-10): ô bước duyệt khai sửa được
 * hiện ở `ApprovalAmendFields`; Đồng ý gửi kèm CHỈ các ô đã đổi (`amendments`). Từ chối
 * không gửi giá trị sửa. Phiếu không khai ô nào ⇒ hộp và thân gửi y như cũ. Ô chọn còn chữ
 * đã gõ mà chưa chọn ⇒ Đồng ý KHÔNG gửi: báo lỗi ngay dưới ô đó + đưa con trỏ về (T-22 —
 * trước đây chữ đó bị bỏ âm thầm, phiếu duyệt không có giá trị nào).
 *
 * Link trong phần mô tả (R-20 của cùng spec — vd link tham chiếu người xin tự ghi) bấm
 * được qua `Linkify` dùng chung: chỉ http(s), tab mới + `rel="noopener noreferrer"`,
 * không dựng HTML từ chuỗi. Mã Jira trần (ABC-123) giữ là chữ — FE không biết host.
 */
import { useEffect, useRef, useState } from "react";
import { t, tNode } from "@/lib/i18n";
import { DECISION_MSG as M } from "@/components/approvals/ApprovalDecisionDialog.messages";
import { Modal } from "@/components/sessions/Modal";
import { Badge, Button, ErrorNote } from "@/components/ui";
import { EgressBindingsPanel } from "@/components/approvals/EgressBindingsPanel";
import { PlannedActionsPanel } from "@/components/approvals/PlannedActionsPanel";
import { ApprovalActorReadiness } from "@/components/approvals/ApprovalActorReadiness";
import { isRejectBlocked, isWaitingForActor } from "@/lib/approvalActorReadiness";
import { TicketViewPanel } from "@/components/approvals/TicketViewPanel";
import { MailViewPanel } from "@/components/approvals/MailViewPanel";
import { mailViewOf } from "@/lib/approvalMailView";
import { EscalatedBadge, QuorumProgress } from "@/components/approvals/GovernanceBadges";
import { useApprovalTitle } from "@/components/approvals/useApprovalTitle";
import { useApprovalLabels } from "@/components/approvals/useApprovalLabels";
import { Linkify } from "@/components/kb/Linkify";
import { ApprovalAmendFields } from "@/components/approvals/ApprovalAmendFields";
import {
  amendmentProblemOf, changedAmendments, currentValue, editableInputsOf, keptPrefilled, unpickedTermError,
  withCardLabels,
  type ApprovalAmendments,
} from "@/lib/approvalAmendments";
import { REASON_NOTE_MIN, approvalStatusLabel, riskLabel, shownAtOf, type Approval } from "@/lib/approvalsApi";
import { fmtDateTime, fmtNumber } from "@/lib/format";
import { deciderLabel, isApprovalSettled } from "@/lib/approvalDecider";

/** Đưa con trỏ về ô tìm của một ô sửa (Modal có thể portal ⇒ tìm trên cả document). */
function focusPicker(name: string) {
  const field = Array.from(document.querySelectorAll<HTMLElement>("[data-amend-field]"))
    .find((el) => el.dataset.amendField === name);
  const control = field?.querySelector<HTMLElement>('[role="combobox"], input, select, textarea');
  control?.focus();
}

export function ApprovalDecisionDialog({
  approval,
  onClose,
  onDecide,
  deciding = false,
  errorMessage,
  fieldErrors,
}: {
  approval: Approval | null;
  onClose: () => void;
  onDecide: (
    status: "approved" | "rejected", note: string, amendments?: ApprovalAmendments,
    prefilled?: string[],
  ) => void;
  deciding?: boolean;
  errorMessage?: string;
  /** Lỗi theo ô sửa (422 `fields`) của lần gửi trước. */
  fieldErrors?: Record<string, string>;
}) {
  const [note, setNote] = useState("");
  const noteRef = useRef<HTMLTextAreaElement>(null);
  const [edits, setEdits] = useState<ApprovalAmendments>({});
  const [showValidation, setShowValidation] = useState(false);
  /** Chữ đang gõ chưa chọn của từng ô chọn có tìm + lỗi FE khi bấm Đồng ý lúc còn chữ đó. */
  const [terms, setTerms] = useState<Record<string, string>>({});
  const [termErrors, setTermErrors] = useState<Record<string, string>>({});
  const title = useApprovalTitle(approval);
  const cardLabels = useApprovalLabels(approval);

  // Mở phiếu khác ⇒ xoá form cũ: giữ lý do của phiếu trước là một đường ghi sai
  // lý do cho phiếu sau.
  useEffect(() => {
    setNote("");
    setEdits({});
    setShowValidation(false);
    setTerms({});
    setTermErrors({});
  }, [approval?.approval_id]);

  if (!approval) return null;

  // Ghi chú chỉ bắt buộc khi Từ chối (ADR-0104); lỗi tự tắt khi đã đủ chữ.
  const noteError = showValidation && note.trim().length < REASON_NOTE_MIN;
  const settled = isApprovalSettled(approval.status);
  const decider = deciderLabel(approval.decided_by);
  // R-21: phiếu người xem thấy nhưng không phải người duyệt — chỉ xem, không quyết định được.
  const readOnly = approval.can_decide === false;
  const mailView = mailViewOf(approval); // phiếu gửi thư (approval-mail-card): khối riêng thay đoạn summary
  const st = approvalStatusLabel(approval.status);
  const risk = riskLabel(approval.payload?.risk);
  const editable = withCardLabels(editableInputsOf(approval), cardLabels);
  const amendmentProblem = amendmentProblemOf(approval);
  // #2156/#2259: Monitor chưa có PAT ⇒ Đồng ý khoá tới khi đã sửa ô; Từ chối khoá ĐÚNG theo
  // quyết định server (`reject_blocked`: bước từ chối có ghi đứng tên người đó — P2-4).
  const waitingActor = isWaitingForActor(approval);
  const rejectBlocked = isRejectBlocked(approval);
  const actorBlocked = waitingActor && Object.keys(changedAmendments(editable, edits)).length === 0;

  function decide(status: "approved" | "rejected") {
    if (deciding || readOnly) return;
    const unpicked = status === "approved"
      ? editable.filter((f) => (terms[f.name] ?? "").trim() !== "") : [];
    // R-20: ô sửa bắt buộc còn trống (giá trị hiệu dụng edits[name] ?? field.value) ⇒ chặn Đồng ý.
    const missingRequired = status === "approved"
      ? editable.filter((f) => f.required && (edits[f.name] ?? currentValue(f)).trim() === "") : [];
    setTermErrors({
      ...Object.fromEntries(unpicked.map((f) => [f.name, unpickedTermError(terms[f.name])])),
      ...Object.fromEntries(missingRequired.map((f) => [f.name, t(M.requiredEmpty)])),
    });
    // Lỗi ghi chú chỉ thuộc về Từ chối: bấm Đồng ý sau đó thì tắt lỗi cũ.
    const noteMissing = status === "rejected" && note.trim().length < REASON_NOTE_MIN;
    setShowValidation(noteMissing);
    if (noteMissing) {
      noteRef.current?.focus();
      return;
    }
    if (unpicked.length > 0) {
      focusPicker(unpicked[0].name);
      return;
    }
    if (missingRequired.length > 0) {
      focusPicker(missingRequired[0].name);
      return;
    }
    // approval-card-prefill R-4/R-8: ô điền sẵn để nguyên cũng được gửi (phiếu duyệt đúng cái đang hiện)
    const kept = status === "approved" ? keptPrefilled(editable, edits) : {};
    const amendments = status === "approved" ? { ...kept, ...changedAmendments(editable, edits) } : {};
    const prefilled = Object.keys(kept);
    const sent = Object.keys(amendments).length > 0 ? amendments : undefined;
    if (prefilled.length > 0) onDecide(status, note.trim(), sent, prefilled);
    else onDecide(status, note.trim(), sent);
  }

  return (
    <Modal
      open
      onClose={onClose}
      size="lg"
      title={title}
      footer={
        // Hai nút quyết định ở chân hộp (ngoài vùng cuộn) ⇒ luôn thấy ở 1280×720 / 1440×900 (#1729).
        settled || readOnly ? undefined : (
          <div className="flex w-full flex-wrap items-center justify-between gap-2">
            <Button variant="danger" disabled={deciding || rejectBlocked} onClick={() => decide("rejected")}>
              {t(M.reject)}
            </Button>
            <Button disabled={deciding || actorBlocked} onClick={() => decide("approved")}>
              {deciding ? t(M.sending) : t(M.approve)}
            </Button>
          </div>
        )
      }
    >
      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
          <Badge className={st.cls}>{st.text}</Badge>
          {risk && <Badge className={risk.cls}>{risk.text}</Badge>}
          {approval.escalated && <EscalatedBadge />}
          <QuorumProgress approvals={approval.approvals} required={approval.required} />
          <span>{t(M.run, { id: approval.run_id })}</span>
          <span>{t(M.createdAt, { time: fmtDateTime(shownAtOf(approval)) })}</span>
          {approval.amount != null && (
            <span>
              {tNode(M.amount, {
                amount: fmtNumber(approval.amount),
                b: (chunks) => <strong className="font-medium text-ink">{chunks}</strong>,
              })}
            </span>
          )}
        </div>

        {/* Tóm tắt đã làm tiêu đề (phiếu không có `title`) ⇒ không lặp lại lần hai. */}
        {approval.payload?.summary && !mailView && approval.payload.summary.trim() !== title && (
          <p className="whitespace-pre-line rounded-xl bg-card-2 px-4 py-3 text-sm leading-6 text-ink" data-i18n="user-content">
            <Linkify text={approval.payload.summary} />
          </p>
        )}
        {approval.payload?.why && (
          <section>
            <h3 className="mb-1 text-sm font-semibold text-ink">{t(M.why)}</h3>
            <p className="text-sm leading-6 text-muted" data-i18n="user-content"><Linkify text={approval.payload.why} /></p>
          </section>
        )}
        {approval.payload?.ai_summary?.text && (
          <section className="rounded-xl border border-line bg-card-2 px-4 py-3">
            <h3 className="mb-1 text-sm font-semibold text-ink">{t(M.aiSummary)}</h3>
            <p className="text-sm leading-6 text-muted" data-i18n="user-content">{approval.payload.ai_summary.text}</p>
          </section>
        )}

        <MailViewPanel approval={approval} />
        <TicketViewPanel approval={approval} />
        <PlannedActionsPanel approval={approval} />
        {!settled && <ApprovalActorReadiness approval={approval} />}
        <EgressBindingsPanel approval={approval} />

        {settled && (
          <p className="rounded-xl bg-status-info-bg px-4 py-3 text-sm text-status-info" role="status">
            {t(M.settled, {
              status: st.text.toLowerCase(),
              hasBy: decider ? "yes" : "no",
              by: decider ?? "",
              hasAt: approval.decided_at ? "yes" : "no",
              at: approval.decided_at ? fmtDateTime(approval.decided_at) : "",
              hasComment: approval.comment ? "yes" : "no",
              comment: approval.comment ?? "",
            })}
          </p>
        )}

        {/* R-21: phiếu chỉ xem — nói rõ vì sao không duyệt được, không che danh sách. */}
        {!settled && readOnly && (
          <p className="rounded-xl bg-status-info-bg px-4 py-3 text-sm leading-6 text-status-info"
            role="status" data-i18n="user-content">
            {approval.decide_blocked_reason?.trim() || t(M.readOnly)}
          </p>
        )}

        {/* Phiếu mở lại sau khi sửa: lượt chạy kiểm lại thấy không còn đủ điều kiện (A5). */}
        {!settled && amendmentProblem && (
          <p className="rounded-xl bg-status-warn-bg px-4 py-3 text-sm leading-6 text-status-warn"
            role="alert" data-i18n="user-content">
            {amendmentProblem}
          </p>
        )}

        {!settled && (
          <ApprovalAmendFields approvalId={approval.approval_id} fields={editable} edits={edits}
            fieldErrors={{ ...fieldErrors, ...termErrors }} disabled={deciding || readOnly}
            onChange={(name, value) => setEdits((all) => ({ ...all, [name]: value }))}
            onTermChange={(name, term) => {
              setTerms((all) => ({ ...all, [name]: term }));
              setTermErrors((all) => {
                const next = { ...all };
                delete next[name];
                return next;
              });
            }} />
        )}

        {!settled && !readOnly && (
          <section className="flex flex-col gap-1.5 border-t border-line pt-4">
            <label htmlFor="approval-reason-note" className="text-sm font-medium text-ink">
              {t(M.note)}
              <span aria-hidden="true" className="text-status-err"> *</span>
              <span className="font-normal text-muted"> {t(M.noteRequiredWhen)}</span>
            </label>
            <textarea
              id="approval-reason-note"
              ref={noteRef}
              aria-invalid={noteError}
              aria-describedby={noteError
                ? "approval-reason-note-hint approval-reason-note-error" : "approval-reason-note-hint"}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              rows={3}
              className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink placeholder:text-muted focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
              placeholder={t(M.notePlaceholder)}
            />
            <p id="approval-reason-note-hint" className="text-xs text-muted">
              {t(M.noteHint, { min: REASON_NOTE_MIN })}
            </p>
            {noteError && (
              <p id="approval-reason-note-error" className="text-xs text-status-err" role="alert">
                {t(M.noteRequiredOnReject, { min: REASON_NOTE_MIN })}
              </p>
            )}
          </section>
        )}

        {errorMessage && <ErrorNote message={errorMessage} />}
      </div>
    </Modal>
  );
}
