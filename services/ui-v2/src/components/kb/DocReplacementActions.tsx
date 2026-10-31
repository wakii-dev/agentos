/**
 * UC8 — Cấp 2 xác nhận / từ chối "văn bản này thay văn bản cũ" (spec
 * kb-doc-faq-lifecycle R-11, D-9, BR-09, BR-10).
 *
 * Chỉ hiện khi hàng nói đây là bản thay thế chưa xác nhận (`supersedes_id` có,
 * `replace_confirmed === false`). Không suy luật ở FE: bản mới chưa sẵn sàng / người
 * xem không phải Cấp 2 ⇒ server trả 409 `REPLACEMENT_NOT_READY` / 403 `LEAD_ONLY` và
 * câu `message_vi` được hiện nguyên văn. Hộp xác nhận nói TRƯỚC 3 kết quả có thể
 * (cutover ngay / hoãn / độc lập) — kết quả thật đọc từ `result.outcome`.
 */
import { useId, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Check, X } from "lucide-react";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import { REPLACEMENT_OUTCOME_LABELS } from "@/lib/kbLabels";
import type { KbLifecycleDocument } from "@/lib/kbDocTypes";
import { Button, ErrorNote } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";
import { DOC_TEXTAREA_CLS, REASON_MAX, docWriteError } from "@/components/kb/DocLifecycleShared";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  confirmAria: { id: "kb.doc-replacement-actions.confirm-aria", defaultMessage: "Xác nhận văn bản mới {title} thay văn bản cũ", description: "aria-label" },
  rejectAria: { id: "kb.doc-replacement-actions.reject-aria", defaultMessage: "Từ chối để văn bản mới {title} thay văn bản cũ", description: "aria-label" },
  confirm: { id: "kb.doc-replacement-actions.confirm", defaultMessage: "Xác nhận thay văn bản cũ", description: "Nút" },
  reject: { id: "kb.doc-replacement-actions.reject", defaultMessage: "Từ chối thay văn bản cũ", description: "Nút" },
  confirmed: { id: "kb.doc-replacement-actions.confirmed", defaultMessage: "Đã xác nhận văn bản mới thay văn bản cũ.", description: "Kết quả mặc định" },
  rejected: { id: "kb.doc-replacement-actions.rejected", defaultMessage: "Đã từ chối — văn bản cũ giữ nguyên, văn bản mới này chuyển sang “Từ chối thay thế”.", description: "Kết quả" },
  error: { id: "kb.doc-replacement-actions.error", defaultMessage: "Không thực hiện được — vui lòng thử lại.", description: "Lỗi" },
  confirmTitle: { id: "kb.doc-replacement-actions.confirm-title", defaultMessage: "Xác nhận văn bản mới thay văn bản cũ", description: "Tiêu đề" },
  close: { id: "kb.doc-replacement-actions.close", defaultMessage: "Đóng", description: "Nút" },
  cancel: { id: "kb.doc-replacement-actions.cancel", defaultMessage: "Huỷ", description: "Nút" },
  sending: { id: "kb.doc-replacement-actions.sending", defaultMessage: "Đang gửi…", description: "Đang gửi" },
  rule1: { id: "kb.doc-replacement-actions.rule1", defaultMessage: "Bản mới đủ điều kiện tra cứu (hoặc bản cũ không còn phục vụ) ⇒ cutover ngay: bản cũ “Bị thay thế”, FAQ của bản cũ được gỡ.", description: "Luật cutover" },
  rule2: { id: "kb.doc-replacement-actions.rule2", defaultMessage: "Bản mới chưa đủ điều kiện ⇒ cutover hoãn: bản cũ tiếp tục phục vụ, hệ thống tự cutover khi bản mới đủ điều kiện.", description: "Luật cutover" },
  rule3: { id: "kb.doc-replacement-actions.rule3", defaultMessage: "Bản cũ đã kết thúc từ trước ⇒ văn bản mới này thành văn bản độc lập.", description: "Luật cutover" },
  rejectNote: { id: "kb.doc-replacement-actions.reject-note", defaultMessage: "Văn bản cũ giữ nguyên. Văn bản mới này kết thúc ở “Từ chối thay thế”.", description: "Ghi chú" },
  reason: { id: "kb.doc-replacement-actions.reason", defaultMessage: "Lý do từ chối", description: "Nhãn" },
  required: { id: "kb.doc-replacement-actions.required", defaultMessage: "(bắt buộc)", description: "Đánh dấu" },
});

type Mode = "confirm" | "reject";

export function DocReplacementActions({
  doc, onChanged, buttonCls, confirmOnly = false,
}: {
  doc: KbLifecycleDocument; onChanged: () => void; buttonCls?: string;
  /** Danh sách văn bản (R-49) chỉ có "Xác nhận thay thế"; từ chối ở trang chi tiết. */
  confirmOnly?: boolean;
}) {
  const [mode, setMode] = useState<Mode | null>(null);
  // Nút = `allowed_actions` của server (Cấp 2, bản thay thế chưa xác nhận; confirm chỉ khi "ready").
  const allowed = doc.allowed_actions ?? [];
  const canConfirm = allowed.includes("replacement_confirm");
  const canReject = !confirmOnly && allowed.includes("replacement_reject");
  if (!canConfirm && !canReject) return null;
  return (
    <>
      {canConfirm && <Button
        variant="ghost" className={buttonCls} onClick={() => setMode("confirm")}
        aria-label={t(MSG.confirmAria, { title: doc.title })}
      >
        <Check className="h-3.5 w-3.5" aria-hidden="true" />
        {t(MSG.confirm)}
      </Button>}
      {canReject && <Button
        variant="ghost" className={buttonCls} onClick={() => setMode("reject")}
        aria-label={t(MSG.rejectAria, { title: doc.title })}
      >
        <X className="h-3.5 w-3.5" aria-hidden="true" />
        {t(MSG.reject)}
      </Button>}
      {mode && (
        <DocReplacementDialog doc={doc} mode={mode} onClose={() => setMode(null)} onChanged={onChanged} />
      )}
    </>
  );
}

function DocReplacementDialog({
  doc, mode, onClose, onChanged,
}: { doc: KbLifecycleDocument; mode: Mode; onClose: () => void; onChanged: () => void }) {
  const reasonId = useId();
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [done, setDone] = useState<string | null>(null);
  const rowVersion = doc.row_version ?? 0;

  const act = useMutation({
    mutationFn: async (): Promise<string> => {
      if (mode === "confirm") {
        const out = await kbLifecycleApi.confirmReplacement(doc.id, rowVersion);
        return REPLACEMENT_OUTCOME_LABELS[out.result.outcome] ?? t(MSG.confirmed);
      }
      await kbLifecycleApi.rejectReplacement(doc.id, { reason: reason.trim(), row_version: rowVersion });
      return t(MSG.rejected);
    },
    onMutate: () => setError(""),
    onSuccess: (msg) => {
      setDone(msg);
      onChanged();
    },
    onError: (err) => {
      const out = docWriteError(err, t(MSG.error));
      setError(out.message);
      if (out.stale) onChanged();
    },
  });

  const confirm = mode === "confirm";
  return (
    <Modal
      open
      onClose={onClose}
      title={confirm ? t(MSG.confirmTitle) : t(MSG.reject)}
      footer={
        done ? (
          <Button onClick={onClose}>{t(MSG.close)}</Button>
        ) : (
          <>
            <Button variant="ghost" onClick={onClose}>{t(MSG.cancel)}</Button>
            <Button
              variant={confirm ? "primary" : "danger"}
              onClick={() => act.mutate()}
              disabled={act.isPending || (!confirm && !reason.trim())}
            >
              {act.isPending ? t(MSG.sending) : confirm ? t(MSG.confirm) : t(MSG.reject)}
            </Button>
          </>
        )
      }
    >
      <div className="flex flex-col gap-3 text-sm text-ink">
        <p className="font-semibold" data-i18n="user-content">{doc.display_code ? `${doc.display_code} · ` : ""}{doc.title}</p>
        {done ? (
          <p className="rounded-xl bg-status-ok-bg px-3 py-2 text-status-ok" role="status">{done}</p>
        ) : confirm ? (
          <ul className="list-disc pl-5 text-xs text-muted">
            <li>{t(MSG.rule1)}</li>
            <li>{t(MSG.rule2)}</li>
            <li>{t(MSG.rule3)}</li>
          </ul>
        ) : (
          <div>
            <p className="text-xs text-muted">{t(MSG.rejectNote)}</p>
            <label htmlFor={reasonId} className="mt-2 block text-xs font-medium text-ink">
              {t(MSG.reason)} <span className="text-status-err">{t(MSG.required)}</span>
            </label>
            <textarea
              id={reasonId} className={DOC_TEXTAREA_CLS} rows={3} value={reason}
              maxLength={REASON_MAX} onChange={(e) => setReason(e.target.value)}
            />
          </div>
        )}
        {error && <ErrorNote message={error} />}
      </div>
    </Modal>
  );
}
