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
import { Badge, Button, ErrorNote, Field } from "@/components/ui";
import { EgressBindingsPanel } from "@/components/approvals/EgressBindingsPanel";
import { PlannedActionsPanel } from "@/components/approvals/PlannedActionsPanel";
import { TicketViewPanel } from "@/components/approvals/TicketViewPanel";
import { AutoApproveToggle } from "@/components/approvals/AutoApproveControls";
import { EscalatedBadge, QuorumProgress } from "@/components/approvals/GovernanceBadges";
import { useApprovalTitle } from "@/components/approvals/useApprovalTitle";
import { Linkify } from "@/components/kb/Linkify";
import { ApprovalAmendFields } from "@/components/approvals/ApprovalAmendFields";
import {
  amendmentProblemOf, changedAmendments, currentValue, editableInputsOf, unpickedTermError,
  type ApprovalAmendments,
} from "@/lib/approvalAmendments";
import {
  REASON_CATEGORIES,
  REASON_CATEGORY_LABELS,
  REASON_NOTE_MIN,
  approvalStatusLabel,
  riskLabel,
  type Approval,
  type ReasonCategory,
} from "@/lib/approvalsApi";
import { fmtDateTime, fmtNumber } from "@/lib/format";
import { deciderLabel } from "@/lib/approvalDecider";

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
    status: "approved" | "rejected", category: ReasonCategory, note: string,
    amendments?: ApprovalAmendments,
  ) => void;
  deciding?: boolean;
  errorMessage?: string;
  /** Lỗi theo ô sửa (422 `fields`) của lần gửi trước. */
  fieldErrors?: Record<string, string>;
}) {
  const [category, setCategory] = useState<ReasonCategory | "">("");
  const [note, setNote] = useState("");
  const [edits, setEdits] = useState<ApprovalAmendments>({});
  const [showValidation, setShowValidation] = useState(false);
  /** Chữ đang gõ chưa chọn của từng ô chọn có tìm + lỗi FE khi bấm Đồng ý lúc còn chữ đó. */
  const [terms, setTerms] = useState<Record<string, string>>({});
  const [termErrors, setTermErrors] = useState<Record<string, string>>({});
  const title = useApprovalTitle(approval);

  // Mở phiếu khác ⇒ xoá form cũ: giữ lý do của phiếu trước là một đường ghi sai
  // lý do cho phiếu sau.
  useEffect(() => {
    setCategory("");
    setNote("");
    setEdits({});
    setShowValidation(false);
    setTerms({});
    setTermErrors({});
  }, [approval?.approval_id]);

  if (!approval) return null;

  const noteValid = note.trim().length >= REASON_NOTE_MIN;
  const categoryValid = category !== "";
  const settled = approval.status === "approved" || approval.status === "rejected";
  const decider = deciderLabel(approval.decided_by);
  // R-21: phiếu người xem thấy nhưng không phải người duyệt — chỉ xem, không quyết định được.
  const readOnly = approval.can_decide === false;
  const st = approvalStatusLabel(approval.status);
  const risk = riskLabel(approval.payload?.risk);
  const editable = editableInputsOf(approval);
  const amendmentProblem = amendmentProblemOf(approval);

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
    if (!categoryValid || !noteValid) setShowValidation(true);
    if (unpicked.length > 0) {
      focusPicker(unpicked[0].name);
      return;
    }
    if (missingRequired.length > 0) {
      focusPicker(missingRequired[0].name);
      return;
    }
    if (!categoryValid || !noteValid) return;
    const amendments = status === "approved" ? changedAmendments(editable, edits) : {};
    onDecide(status, category as ReasonCategory, note.trim(),
      Object.keys(amendments).length > 0 ? amendments : undefined);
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
            <Button variant="danger" disabled={deciding} onClick={() => decide("rejected")}>
              {t(M.reject)}
            </Button>
            <Button disabled={deciding} onClick={() => decide("approved")}>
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
          <span>{t(M.createdAt, { time: fmtDateTime(approval.created_at) })}</span>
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
        {approval.payload?.summary && approval.payload.summary.trim() !== title && (
          <p className="rounded-xl bg-card-2 px-4 py-3 text-sm leading-6 text-ink" data-i18n="user-content">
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

        <TicketViewPanel approval={approval} />
        <PlannedActionsPanel approval={approval} />
        <AutoApproveToggle approval={approval} />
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
          <section className="flex flex-col gap-3 border-t border-line pt-4">
            <Field label={t(M.reasonCategory)} id="approval-reason-category">
              <select
                id="approval-reason-category"
                required
                aria-required="true"
                value={category}
                onChange={(e) => setCategory(e.target.value as ReasonCategory)}
                className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
              >
                <option value="">{t(M.chooseCategory)}</option>
                {REASON_CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {t(REASON_CATEGORY_LABELS[c])}
                  </option>
                ))}
              </select>
            </Field>
            {showValidation && !categoryValid && (
              <p className="text-xs text-status-err" role="alert">{t(M.categoryRequired)}</p>
            )}

            <Field
              label={t(M.reasonNote)}
              id="approval-reason-note"
              hint={t(M.noteCount, { count: note.trim().length, min: REASON_NOTE_MIN })}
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
                placeholder={t(M.notePlaceholder)}
              />
            </Field>
            {showValidation && !noteValid && (
              <p className="text-xs text-status-err" role="alert">
                {t(M.noteTooShort, { min: REASON_NOTE_MIN })}
              </p>
            )}
          </section>
        )}

        {errorMessage && <ErrorNote message={errorMessage} />}
      </div>
    </Modal>
  );
}
