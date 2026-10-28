/**
 * Gỡ một FAQ Đã duyệt (spec kb-doc-faq-lifecycle R-8 / UC10) — lý do bắt buộc, mã
 * `GO_LE` (v2 R-36), rút khỏi tra cứu ngay, không khôi phục. Chỉ mở khi `allowed_actions`
 * có `remove` (bước cuối).
 */
import { useId, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { kbFaqApi } from "@/lib/kbFaqApi";
import type { KbFaq } from "@/lib/kbFaqTypes";
import { Button, ErrorNote } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";
import { REASON_MAX, readWriteError, useFaqRefresh } from "@/components/kb/FaqGateFlow";

const TEXTAREA_CLS =
  "mt-1 w-full rounded-xl border border-line bg-card px-3 py-2 text-sm text-ink " +
  "focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

export function FaqRemoveDialog({ row, code, onClose }: {
  row: KbFaq; code: string; onClose: () => void;
}) {
  const refresh = useFaqRefresh();
  const id = useId();
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");

  const remove = useMutation({
    mutationFn: () => kbFaqApi.removeFaq(row.id, {
      reason: reason.trim(), row_version: row.row_version ?? 0,
    }),
    onMutate: () => setError(""),
    onSuccess: () => { refresh(); onClose(); },
    onError: (err) => {
      const failure = readWriteError(err, "Không gỡ được FAQ.");
      if (failure.stale) refresh();
      setError(failure.message);
    },
  });

  return (
    <Modal
      open onClose={onClose} title={`Gỡ ${code}`}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>Quay lại</Button>
          <Button variant="danger" disabled={!reason.trim() || remove.isPending}
            onClick={() => remove.mutate()}>
            Gỡ FAQ
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3 text-sm">
        <p className="text-ink">{row.question}</p>
        <div>
          <label htmlFor={id} className="text-xs font-medium text-ink">
            Lý do gỡ <span className="text-status-err">(bắt buộc)</span>
          </label>
          <textarea id={id} className={TEXTAREA_CLS} rows={3} maxLength={REASON_MAX} value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="Ví dụ: nội dung đã thay đổi theo thông báo mới." />
        </div>
        <p className="rounded-xl bg-card-2 px-3 py-2 text-xs text-muted">
          FAQ rút khỏi tra cứu ngay, ghi mã GO_LE. Không khôi phục.
        </p>
        {error && <ErrorNote message={error} />}
      </div>
    </Modal>
  );
}
