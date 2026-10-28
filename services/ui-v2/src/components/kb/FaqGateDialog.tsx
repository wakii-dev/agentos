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
      setError("Nhập lý do vượt cổng.");
      return;
    }
    setError("");
    approve.mutate({ override_gate: true, override_reason: reason.trim() });
  };

  return (
    <Modal
      open onClose={onClose} size="lg" title={`Không duyệt được ${code}`}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>Đóng</Button>
          {onEdit && (row.allowed_actions ?? []).includes("edit") && (
            <Button variant="ghost" onClick={() => { onClose(); onEdit(); }}>Sửa câu trả lời</Button>
          )}
          {canOverride && (
            <Button variant="danger" onClick={submit} disabled={approve.isPending}>
              Vượt cổng & duyệt
            </Button>
          )}
        </>
      }
    >
      <div className="flex flex-col gap-3 text-sm">
        <div className="rounded-xl bg-card-2 p-3">
          <p className="text-xs font-semibold uppercase text-muted">Câu hỏi</p>
          <p className="text-ink">{row.question}</p>
          <p className="mt-2 text-xs font-semibold uppercase text-muted">Câu trả lời</p>
          <p className="text-ink">{row.answer}</p>
        </div>
        <FaqGatePanel gate={gate} canOverride={canOverride} reason={reason} onReason={setReason} />
        {error && <ErrorNote message={error} />}
      </div>
    </Modal>
  );
}
