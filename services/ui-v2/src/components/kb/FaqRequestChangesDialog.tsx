/**
 * R-6 (#9) — "Yêu cầu chỉnh sửa": gửi FAQ lại cho người soạn kèm ghi chú.
 *
 * Ghi chú **bắt buộc** (backend trả 422 nếu rỗng/toàn khoảng trắng): một yêu cầu
 * chỉnh sửa không nói sửa gì thì người nhận không làm được gì. Nút Gửi vì thế khoá
 * tới khi có chữ — chặn ở đây để người dùng không phải nhận lỗi sau khi bấm.
 *
 * Hành động này rút FAQ khỏi câu trả lời nhanh (`changes_requested` không được
 * router phục vụ) và ghi một dòng `kb_gate_log`, nên hộp thoại nói rõ cả hai điều.
 */
import { useId, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { faqErrorMessage, kbFaqApi } from "@/lib/kbFaqApi";
import type { KbFaq } from "@/lib/kbFaqTypes";
import { Button, ErrorNote } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";

const TEXTAREA_CLS =
  "mt-1 w-full rounded-xl border border-line bg-card px-3 py-2 text-sm text-ink " +
  "focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

export function FaqRequestChangesDialog({
  faq, onClose,
}: { faq: KbFaq; onClose: () => void }) {
  const qc = useQueryClient();
  const noteId = useId();
  const [note, setNote] = useState("");
  const [error, setError] = useState("");

  const send = useMutation({
    mutationFn: () => kbFaqApi.requestChanges(faq.id, note.trim()),
    onMutate: () => setError(""),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["kb", "faq"] });
      qc.invalidateQueries({ queryKey: ["kb", "gate-log"] });
      onClose();
    },
    onError: (err) =>
      setError(faqErrorMessage(err, "Không gửi được yêu cầu chỉnh sửa — vui lòng thử lại.")),
  });

  return (
    <Modal
      open
      onClose={onClose}
      title={`Yêu cầu chỉnh sửa FAQ #${faq.id}`}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>Huỷ</Button>
          <Button onClick={() => send.mutate()} disabled={send.isPending || !note.trim()}>
            {send.isPending ? "Đang gửi…" : "Gửi yêu cầu"}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3 text-sm">
        <p className="text-ink">{faq.question}</p>
        <p className="text-xs text-muted">
          FAQ sẽ chuyển sang “Yêu cầu chỉnh sửa” và tạm không dùng để trả lời nhanh.
          Người soạn sửa rồi lưu lại sẽ quay về hàng chờ duyệt.
        </p>

        <div>
          <label htmlFor={noteId} className="text-xs font-medium text-ink">
            Cần sửa gì? <span className="text-status-err">(bắt buộc)</span>
          </label>
          <textarea
            id={noteId}
            className={TEXTAREA_CLS}
            rows={4}
            value={note}
            maxLength={1000}
            onChange={(e) => setNote(e.target.value)}
            placeholder="Ví dụ: thiếu mốc 3 ngày làm việc ở bước nộp đơn."
          />
        </div>

        {error && <ErrorNote message={error} />}
      </div>
    </Modal>
  );
}
