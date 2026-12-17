/**
 * Hộp ghi chú của "Từ chối" (spec approval-mail-row-reject-note R-5, R-6) — dùng cho MỌI loại phiếu.
 *
 * Ghi chú chỉ được hỏi khi từ chối (ADR-0115 giữ phần "bắt buộc ≥ `REASON_NOTE_MIN` ký tự khi Từ chối";
 * hộp quyết định không còn ô ghi chú nên Đồng ý gửi ngay). Chồng lên hộp quyết định bằng `Modal`
 * dùng chung (ngăn xếp có sẵn: Esc chỉ đóng hộp trên cùng), nên Huỷ / Esc chỉ đóng hộp này, phiếu
 * vẫn mở và chưa gửi gì.
 *
 * Component cha giữ nó luôn được gắn (`open` bật/tắt) để chữ đã gõ còn lại khi Huỷ rồi mở lại trên
 * cùng phiếu; đổi `approvalId` thì xoá. `Modal` tự đưa focus vào nút đóng ở lần mở ⇒ con trỏ được
 * đưa về ô ghi chú trong effect của component này (effect của con chạy trước effect của cha).
 *
 * Lỗi của server hiện ngay trong hộp này (`errorMessage` do cha lọc: chỉ lỗi của chính lần gửi từ
 * chối), chữ đã gõ còn nguyên; đang gửi ⇒ khoá cả hai nút, không gửi hai lần.
 */
import { useEffect, useRef, useState } from "react";
import { t } from "@/lib/i18n";
import { DECISION_MSG as M } from "@/components/approvals/ApprovalDecisionDialog.messages";
import { Modal } from "@/components/sessions/Modal";
import { Button, ErrorNote } from "@/components/ui";
import { REASON_NOTE_MIN } from "@/lib/approvalsApi";

export function ApprovalRejectDialog({
  approvalId,
  open,
  deciding = false,
  errorMessage,
  onCancel,
  onConfirm,
}: {
  approvalId: string;
  open: boolean;
  deciding?: boolean;
  errorMessage?: string;
  onCancel: () => void;
  /** Gọi với ghi chú ĐÃ trim, chỉ khi đủ `REASON_NOTE_MIN` ký tự. */
  onConfirm: (note: string) => void;
}) {
  const [note, setNote] = useState("");
  const [showValidation, setShowValidation] = useState(false);
  const noteRef = useRef<HTMLTextAreaElement>(null);

  // Mở phiếu khác ⇒ xoá chữ cũ: giữ lý do của phiếu trước là một đường ghi sai lý do cho phiếu sau.
  useEffect(() => {
    setNote("");
    setShowValidation(false);
  }, [approvalId]);

  useEffect(() => {
    if (!open) return;
    setShowValidation(false);
    noteRef.current?.focus();
  }, [open]);

  const tooShort = note.trim().length < REASON_NOTE_MIN;
  const noteError = showValidation && tooShort;

  function confirm() {
    if (deciding) return;
    if (tooShort) {
      setShowValidation(true);
      noteRef.current?.focus();
      return;
    }
    onConfirm(note.trim());
  }

  return (
    <Modal
      open={open}
      onClose={() => {
        if (!deciding) onCancel();
      }}
      title={t(M.rejectTitle)}
      footer={
        <>
          <Button variant="ghost" disabled={deciding} onClick={onCancel}>
            {t(M.rejectCancel)}
          </Button>
          <Button variant="danger" disabled={deciding} onClick={confirm}>
            {deciding ? t(M.sending) : t(M.rejectConfirm)}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-1.5">
        <label htmlFor="approval-reject-note" className="text-sm font-medium text-ink">
          {t(M.note)}
          <span aria-hidden="true" className="text-status-err"> *</span>
        </label>
        <textarea
          id="approval-reject-note"
          ref={noteRef}
          aria-invalid={noteError}
          aria-describedby={noteError ? "approval-reject-note-hint approval-reject-note-error" : "approval-reject-note-hint"}
          value={note}
          onChange={(e) => setNote(e.target.value)}
          rows={4}
          className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink placeholder:text-muted focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
          placeholder={t(M.rejectPlaceholder)}
        />
        <p id="approval-reject-note-hint" className="text-xs text-muted">
          {t(M.rejectHint, { min: REASON_NOTE_MIN })}
        </p>
        {noteError && (
          <p id="approval-reject-note-error" className="text-xs text-status-err" role="alert">
            {t(M.noteRequiredOnReject, { min: REASON_NOTE_MIN })}
          </p>
        )}
        {errorMessage && <ErrorNote message={errorMessage} />}
      </div>
    </Modal>
  );
}
