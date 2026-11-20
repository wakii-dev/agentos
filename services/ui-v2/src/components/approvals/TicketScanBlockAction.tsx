/**
 * Nhãn + nút «Cho quét lại» trên phiếu BỊ TỪ CHỐI (spec approvals-rejected-block-failed-runs R-2).
 *
 * Đọc `approval.scan_block` (cấp ticket, server tính — `GET /approvals`): vắng ⇒ không render.
 * `active` ⇒ nhãn «Đang dừng quét ticket» (ai thấy phiếu cũng thấy) + nút CHỈ khi `can_release`
 * (admin / lead của domain / người đã từ chối; server vẫn là cổng cuối, 403). `released` ⇒ nhãn
 * «Đã cho quét lại bởi … lúc …». Bấm nút mở hộp có ghi chú TUỲ CHỌN và nói rõ đây chỉ là mở chặn:
 * ticket được quét khi nó cập nhật trên Jira lần sau, không chạy ngay (OQ-5).
 *
 * Dùng lại `components/sessions/Modal` (focus-trap + Esc + aria-modal).
 */
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Modal } from "@/components/sessions/Modal";
import { Badge, Button, ErrorNote } from "@/components/ui";
import { FAILED_MSG, SCAN_MSG, actionErrorMessage } from "@/components/approvals/FailedRunsPanel.messages";
import { SCAN_BLOCK_NOTE_MAX, approvalsApi, type Approval } from "@/lib/approvalsApi";
import { fmtDateTime } from "@/lib/format";
import { ApiError } from "@/lib/http";
import { t, tNode } from "@/lib/i18n";

const NOTE_ID = "scan-block-release-note";

export function TicketScanBlockAction({ approval }: { approval: Approval }) {
  const queryClient = useQueryClient();
  const block = approval.scan_block;
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  const [error, setError] = useState("");

  const release = useMutation({
    mutationFn: () => approvalsApi.releaseScanBlock(approval.approval_id, note),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["approvals"] });
      setOpen(false);
      setNote("");
      setError("");
    },
    onError: (err) => {
      setError(actionErrorMessage(err));
      // 409/404: phiếu/ticket đã đổi trạng thái ⇒ đọc lại để nhãn nói đúng.
      if (err instanceof ApiError && (err.status === 409 || err.status === 404)) {
        void queryClient.invalidateQueries({ queryKey: ["approvals"] });
      }
    },
  });

  if (!block) return null;
  if (block.status === "released") {
    return (
      <span className="text-xs text-muted" data-i18n="user-content">
        {tNode(SCAN_MSG.labelReleased, {
          name: block.released_by ?? "",
          time: fmtDateTime(block.released_at ?? null),
          b: (chunks) => <strong className="font-medium text-ink">{chunks}</strong>,
        })}
      </span>
    );
  }

  const title = t(SCAN_MSG.releaseTitle, { key: block.item_key });
  const close = () => {
    if (release.isPending) return;
    setOpen(false);
    setError("");
  };
  return (
    <>
      <Badge className="bg-status-warn-bg text-status-warn">{t(SCAN_MSG.labelActive)}</Badge>
      {block.can_release && (
        <Button variant="ghost" aria-label={title} onClick={() => setOpen(true)}>
          {t(SCAN_MSG.release)}
        </Button>
      )}
      {open && (
        <Modal
          open
          onClose={close}
          title={title}
          footer={
            <>
              <Button variant="ghost" onClick={close} disabled={release.isPending}>{t(FAILED_MSG.cancel)}</Button>
              <Button onClick={() => release.mutate()} disabled={release.isPending}>
                {release.isPending ? t(FAILED_MSG.sending) : t(SCAN_MSG.release)}
              </Button>
            </>
          }
        >
          <div className="flex flex-col gap-3">
            <p className="text-sm leading-6 text-muted">{t(SCAN_MSG.dialogBody, { key: block.item_key })}</p>
            <label htmlFor={NOTE_ID} className="text-sm font-medium text-ink">{t(SCAN_MSG.noteLabel)}</label>
            <textarea
              id={NOTE_ID}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              maxLength={SCAN_BLOCK_NOTE_MAX}
              rows={3}
              className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink placeholder:text-muted focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
            />
            {error && <ErrorNote message={error} />}
          </div>
        </Modal>
      )}
    </>
  );
}
