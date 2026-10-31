/**
 * Hộp thoại khi "Duyệt" bị cổng bám văn bản chặn (422 `GATE_BLOCKED`, R-10b / D-14).
 *
 * Người giữ bước cuối (`override_gate` trong `allowed_actions`) được "Vượt cổng & duyệt"
 * kèm lý do bắt buộc ≤ 500 ký tự — gửi lại `approveFaq` với `override_gate` +
 * `override_reason` + CÙNG `row_version`. Người khác chỉ có "Sửa câu trả lời".
 */
import { useState } from "react";
import type { KbFaq, KbGateBlocked } from "@/lib/kbFaqTypes";
import { Button, ErrorNote } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";
import { FaqGatePanel } from "@/components/kb/FaqGatePanel";
import { canOverrideGate, useFaqApprove } from "@/components/kb/FaqGateFlow";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  needReason: { id: "kb.faq-gate-dialog.need-reason", defaultMessage: "Nhập lý do vượt cổng.", description: "Lỗi: thiếu lý do" },
  title: { id: "kb.faq-gate-dialog.title", defaultMessage: "Không duyệt được {code}", description: "Tiêu đề; {code} = mã FAQ" },
  close: { id: "kb.faq-gate-dialog.close", defaultMessage: "Đóng", description: "Nút đóng" },
  edit: { id: "kb.faq-gate-dialog.edit", defaultMessage: "Sửa câu trả lời", description: "Nút sửa câu trả lời" },
  override: { id: "kb.faq-gate-dialog.override", defaultMessage: "Vượt cổng & duyệt", description: "Nút vượt cổng và duyệt" },
  question: { id: "kb.faq-gate-dialog.question", defaultMessage: "Câu hỏi", description: "Nhãn" },
  answer: { id: "kb.faq-gate-dialog.answer", defaultMessage: "Câu trả lời", description: "Nhãn" },
});

export function FaqGateDialog({ row, gate, code, onClose, onEdit, onDone }: {
  row: KbFaq;
  gate: KbGateBlocked;
  /** Mã hiển thị của FAQ (VB-…-Fnnn hoặc #id). */
  code: string;
  onClose: () => void;
  onEdit?: () => void;
  onDone?: (saved: KbFaq) => void;
}) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const canOverride = canOverrideGate(row);
  const approve = useFaqApprove(row, {
    onDone: (saved) => { onDone?.(saved); onClose(); },
    onError: (failure) => setError(failure.message),
  });

  const submit = () => {
    if (!reason.trim()) {
      setError(t(MSG.needReason));
      return;
    }
    setError("");
    approve.mutate({ override_gate: true, override_reason: reason.trim() });
  };

  return (
    <Modal
      open onClose={onClose} size="lg" title={t(MSG.title, { code })}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>{t(MSG.close)}</Button>
          {onEdit && (row.allowed_actions ?? []).includes("edit") && (
            <Button variant="ghost" onClick={() => { onClose(); onEdit(); }}>{t(MSG.edit)}</Button>
          )}
          {canOverride && (
            <Button variant="danger" onClick={submit} disabled={approve.isPending}>
              {t(MSG.override)}
            </Button>
          )}
        </>
      }
    >
      <div className="flex flex-col gap-3 text-sm">
        <div className="rounded-xl bg-card-2 p-3">
          <p className="text-xs font-semibold uppercase text-muted">{t(MSG.question)}</p>
          <p className="text-ink" data-i18n="user-content">{row.question}</p>
          <p className="mt-2 text-xs font-semibold uppercase text-muted">{t(MSG.answer)}</p>
          <p className="text-ink" data-i18n="user-content">{row.answer}</p>
        </div>
        <FaqGatePanel gate={gate} canOverride={canOverride} reason={reason} onReason={setReason} />
        {error && <ErrorNote message={error} />}
      </div>
    </Modal>
  );
}
