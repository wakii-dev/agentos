/**
 * Hộp quyết định một phiếu duyệt (parity v2 `components/approvals/ApprovalDetailSheet.tsx`).
 *
 * Dùng lại `components/sessions/Modal` — overlay DUY NHẤT của ui-v2 đã có
 * focus-trap + Esc + `aria-modal` (rules.md §3.7 P1); không dựng overlay thứ hai.
 *
 * Ghi chú (ADR-0115, spec approval-mail-row-reject-note): hộp này KHÔNG còn ô ghi chú. Đồng ý gửi ngay
 * (ghi chú `""`); bấm Từ chối mở `ApprovalRejectDialog` chồng lên hộp này để hỏi ghi chú (bắt buộc
 * ≥ `REASON_NOTE_MIN` ký tự — một phiếu bị từ chối mà không nói rõ vì sao là không truy vết được).
 * Ghi chú chỉ lưu ở nhật ký duyệt, không đăng lên Jira.
 *
 * Lỗi của lần quyết định hiện NGAY CHỖ người dùng vừa bấm: lần Đồng ý ⇒ ở đáy hộp này; lần gửi từ
 * chối ⇒ trong hộp ghi chú khi nó đang mở (không hiện ở hai nơi). Lời lỗi của lần Đồng ý trước không
 * được hiện trong hộp từ chối vừa mở. Đặc biệt là 403 "tự duyệt việc của mình" — lời do backend viết,
 * FE không diễn giải lại.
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
import { useEffect, useState } from "react";
import { t, tNode } from "@/lib/i18n";
import { DECISION_MSG as M } from "@/components/approvals/ApprovalDecisionDialog.messages";
import { Modal } from "@/components/sessions/Modal";
import { Badge, Button, ErrorNote } from "@/components/ui";
import { ApprovalRejectDialog } from "@/components/approvals/ApprovalRejectDialog";
import { EgressBindingsPanel } from "@/components/approvals/EgressBindingsPanel";
import { PlannedActionsPanel } from "@/components/approvals/PlannedActionsPanel";
import { ApprovalActorReadiness } from "@/components/approvals/ApprovalActorReadiness";
import { isRejectBlocked, isWaitingForActor } from "@/lib/approvalActorReadiness";
import { TicketViewPanel } from "@/components/approvals/TicketViewPanel";
import { MailViewPanel } from "@/components/approvals/MailViewPanel";
import { mailViewOf } from "@/lib/approvalMailView";
import { EscalatedBadge, QuorumProgress } from "@/components/approvals/GovernanceBadges";
import { useApprovalTitle } from "@/components/approvals/useApprovalTitle";
import { approvalStepLabelOf } from "@/lib/approvalStepLabel";
import { useApprovalLabels } from "@/components/approvals/useApprovalLabels";
import { Linkify } from "@/components/kb/Linkify";
import { ApprovalAmendFields } from "@/components/approvals/ApprovalAmendFields";
import {
  amendmentProblemOf, changedAmendments, currentValue, editableInputsOf, keptPrefilled, unpickedTermError,
  withCardLabels,
  type ApprovalAmendments,
} from "@/lib/approvalAmendments";
import { approvalStatusLabel, riskLabel, shownAtOf, type Approval } from "@/lib/approvalsApi";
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
  const [edits, setEdits] = useState<ApprovalAmendments>({});
  /** Hộp ghi chú của Từ chối đang mở (chồng lên hộp này). */
  const [rejectOpen, setRejectOpen] = useState(false);
  /** Lần gửi gần nhất đến từ nút nào — để lời lỗi hiện đúng ở nơi người dùng vừa bấm. */
  const [lastSent, setLastSent] = useState<"approved" | "rejected" | null>(null);
  /** Chữ đang gõ chưa chọn của từng ô chọn có tìm + lỗi FE khi bấm Đồng ý lúc còn chữ đó. */
  const [terms, setTerms] = useState<Record<string, string>>({});
  const [termErrors, setTermErrors] = useState<Record<string, string>>({});
  const title = useApprovalTitle(approval);
  const stepLabel = approvalStepLabelOf(approval, title);
  const cardLabels = useApprovalLabels(approval);

  // Mở phiếu khác ⇒ xoá form cũ (hộp ghi chú tự xoá chữ khi đổi `approvalId`).
  useEffect(() => {
    setEdits({});
    setRejectOpen(false);
    setLastSent(null);
    setTerms({});
    setTermErrors({});
  }, [approval?.approval_id]);

  if (!approval) return null;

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
  /** Hộp ghi chú chỉ hiện khi phiếu còn quyết định được (phiếu vừa đóng / chỉ xem ở lần đọc lại ⇒ tự tắt). */
  const rejectShown = rejectOpen && !settled && !readOnly;
  // Lời lỗi hiện đúng MỘT nơi: trong hộp ghi chú khi nó đang mở; còn ở đây thì chỉ khi nó không thuộc một
  // lần gửi từ chối đã bị Huỷ (lời cũ của hộp đã đóng không được treo lại ở đáy hộp này).
  const showOuterError = !!errorMessage && !rejectShown && (lastSent !== "rejected" || rejectOpen);

  function approve() {
    if (deciding || readOnly) return;
    const unpicked = editable.filter((f) => (terms[f.name] ?? "").trim() !== "");
    // R-20: ô sửa bắt buộc còn trống (giá trị hiệu dụng edits[name] ?? field.value) ⇒ chặn Đồng ý.
    const missingRequired = editable.filter((f) => f.required && (edits[f.name] ?? currentValue(f)).trim() === "");
    setTermErrors({
      ...Object.fromEntries(unpicked.map((f) => [f.name, unpickedTermError(terms[f.name])])),
      ...Object.fromEntries(missingRequired.map((f) => [f.name, t(M.requiredEmpty)])),
    });
    if (unpicked.length > 0) {
      focusPicker(unpicked[0].name);
      return;
    }
    if (missingRequired.length > 0) {
      focusPicker(missingRequired[0].name);
      return;
    }
    // approval-card-prefill R-4/R-8: ô điền sẵn để nguyên cũng được gửi (phiếu duyệt đúng cái đang hiện)
    const kept = keptPrefilled(editable, edits);
    const amendments = { ...kept, ...changedAmendments(editable, edits) };
    const prefilled = Object.keys(kept);
    const sent = Object.keys(amendments).length > 0 ? amendments : undefined;
    setLastSent("approved");
    // Đồng ý không có ghi chú (ADR-0115, approval-mail-row-reject-note R-4): chữ ký `onDecide` giữ nguyên.
    if (prefilled.length > 0) onDecide("approved", "", sent, prefilled);
    else onDecide("approved", "", sent);
  }

  /** Gửi từ chối với ghi chú từ hộp ghi chú; Từ chối không gửi giá trị sửa. */
  function reject(note: string) {
    if (deciding || readOnly || rejectBlocked) return;
    setLastSent("rejected");
    onDecide("rejected", note, undefined);
  }

  return (
    <>
    <Modal
      open
      onClose={onClose}
      size="lg"
      title={title}
      footer={
        // Hai nút quyết định ở chân hộp (ngoài vùng cuộn) ⇒ luôn thấy ở 1280×720 / 1440×900 (#1729).
        settled || readOnly ? undefined : (
          <div className="flex w-full flex-wrap items-center justify-between gap-2">
            <Button variant="danger" disabled={deciding || rejectBlocked} onClick={() => {
              setLastSent(null); // lời lỗi của lần Đồng ý trước không thuộc hộp từ chối vừa mở
              setRejectOpen(true);
            }}>
              {t(M.reject)}
            </Button>
            <Button disabled={deciding || actorBlocked} onClick={approve}>
              {deciding ? t(M.sending) : t(M.approve)}
            </Button>
          </div>
        )
      }
    >
      <div className="flex flex-col gap-4">
        {/* #3287 R-8: tiêu đề là tên quy trình ⇒ tên bước ngay dưới tiêu đề (cùng nguồn với danh sách). */}
        {stepLabel && !mailView && (
          <p className="-mt-2 text-sm text-muted" data-i18n="user-content" data-testid="approval-step-label">{stepLabel}</p>
        )}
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

        {showOuterError && <ErrorNote message={errorMessage ?? ""} />}
      </div>
    </Modal>
    <ApprovalRejectDialog
      approvalId={approval.approval_id}
      open={rejectShown}
      deciding={deciding}
      errorMessage={lastSent === "rejected" ? errorMessage : undefined}
      onCancel={() => setRejectOpen(false)}
      onConfirm={reject}
    />
    </>
  );
}
