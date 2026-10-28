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
        aria-label={`Xác nhận thay thế văn bản: ${doc.title}`}
      >
        <Check className="h-3.5 w-3.5" aria-hidden="true" />
        Xác nhận thay thế
      </Button>}
      {canReject && <Button
        variant="ghost" className={buttonCls} onClick={() => setMode("reject")}
        aria-label={`Từ chối thay thế văn bản: ${doc.title}`}
      >
        <X className="h-3.5 w-3.5" aria-hidden="true" />
        Từ chối thay thế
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
        return REPLACEMENT_OUTCOME_LABELS[out.result.outcome] ?? "Đã xác nhận thay thế.";
      }
      await kbLifecycleApi.rejectReplacement(doc.id, { reason: reason.trim(), row_version: rowVersion });
      return "Đã từ chối thay thế — văn bản cũ giữ nguyên, văn bản này chuyển sang “Từ chối thay thế”.";
    },
    onMutate: () => setError(""),
    onSuccess: (msg) => {
      setDone(msg);
      onChanged();
    },
    onError: (err) => {
      const out = docWriteError(err, "Không thực hiện được — vui lòng thử lại.");
      setError(out.message);
      if (out.stale) onChanged();
    },
  });

  const confirm = mode === "confirm";
  return (
    <Modal
      open
      onClose={onClose}
      title={confirm ? "Xác nhận văn bản thay thế" : "Từ chối thay thế"}
      footer={
        done ? (
          <Button onClick={onClose}>Đóng</Button>
        ) : (
          <>
            <Button variant="ghost" onClick={onClose}>Huỷ</Button>
            <Button
              variant={confirm ? "primary" : "danger"}
              onClick={() => act.mutate()}
              disabled={act.isPending || (!confirm && !reason.trim())}
            >
              {act.isPending ? "Đang gửi…" : confirm ? "Xác nhận thay thế" : "Từ chối thay thế"}
            </Button>
          </>
        )
      }
    >
      <div className="flex flex-col gap-3 text-sm text-ink">
        <p className="font-semibold">{doc.display_code ? `${doc.display_code} · ` : ""}{doc.title}</p>
        {done ? (
          <p className="rounded-xl bg-status-ok-bg px-3 py-2 text-status-ok" role="status">{done}</p>
        ) : confirm ? (
          <ul className="list-disc pl-5 text-xs text-muted">
            <li>Bản mới đủ điều kiện tra cứu (hoặc bản cũ không còn phục vụ) ⇒ cutover ngay: bản cũ “Bị thay thế”, FAQ của bản cũ được gỡ.</li>
            <li>Bản mới chưa đủ điều kiện ⇒ cutover hoãn: bản cũ tiếp tục phục vụ, hệ thống tự cutover khi bản mới đủ điều kiện.</li>
            <li>Bản cũ đã kết thúc từ trước ⇒ văn bản này thành văn bản độc lập.</li>
          </ul>
        ) : (
          <div>
            <p className="text-xs text-muted">Văn bản cũ giữ nguyên. Văn bản này kết thúc ở “Từ chối thay thế”.</p>
            <label htmlFor={reasonId} className="mt-2 block text-xs font-medium text-ink">
              Lý do từ chối <span className="text-status-err">(bắt buộc)</span>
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
