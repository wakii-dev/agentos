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
import { REASON_MAX, readWriteError, requireFaqRowVersion, useFaqRefresh } from "@/components/kb/FaqGateFlow";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  error: { id: "kb.faq-remove-dialog.error", defaultMessage: "Không gỡ được FAQ.", description: "Lỗi gỡ FAQ" },
  title: { id: "kb.faq-remove-dialog.title", defaultMessage: "Gỡ {code}", description: "Tiêu đề hộp thoại gỡ; {code} = mã FAQ" },
  back: { id: "kb.faq-remove-dialog.back", defaultMessage: "Quay lại", description: "Nút quay lại" },
  submit: { id: "kb.faq-remove-dialog.submit", defaultMessage: "Gỡ FAQ", description: "Nút xác nhận gỡ FAQ" },
  reason: { id: "kb.faq-remove-dialog.reason", defaultMessage: "Lý do gỡ", description: "Nhãn ô lý do gỡ" },
  required: { id: "kb.faq-remove-dialog.required", defaultMessage: "(bắt buộc)", description: "Đánh dấu trường bắt buộc" },
  placeholder: { id: "kb.faq-remove-dialog.placeholder", defaultMessage: "Ví dụ: nội dung đã thay đổi theo thông báo mới.", description: "Ví dụ lý do gỡ" },
  note: { id: "kb.faq-remove-dialog.note", defaultMessage: "FAQ rút khỏi tra cứu ngay, ghi mã GO_LE. Không khôi phục.", description: "Giải thích hậu quả gỡ FAQ" },
});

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
      reason: reason.trim(), row_version: requireFaqRowVersion(row.row_version),
    }),
    onMutate: () => setError(""),
    onSuccess: () => { refresh(); onClose(); },
    onError: (err) => {
      const failure = readWriteError(err, t(MSG.error));
      if (failure.stale) refresh();
      setError(failure.message);
    },
  });

  return (
    <Modal
      open onClose={onClose} title={t(MSG.title, { code })}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>{t(MSG.back)}</Button>
          <Button variant="danger" disabled={!reason.trim() || remove.isPending}
            onClick={() => remove.mutate()}>
            {t(MSG.submit)}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3 text-sm">
        <p className="text-ink" data-i18n="user-content">{row.question}</p>
        <div>
          <label htmlFor={id} className="text-xs font-medium text-ink">
            {t(MSG.reason)} <span className="text-status-err">{t(MSG.required)}</span>
          </label>
          <textarea id={id} className={TEXTAREA_CLS} rows={3} maxLength={REASON_MAX} value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder={t(MSG.placeholder)} />
        </div>
        <p className="rounded-xl bg-card-2 px-3 py-2 text-xs text-muted">
          {t(MSG.note)}
        </p>
        {error && <ErrorNote message={error} />}
      </div>
    </Modal>
  );
}
