/**
 * Hộp xác nhận GỠ một văn bản theo vòng đời (spec kb-feedback-wave **R-2** #14 +
 * kb-doc-faq-lifecycle UC5/UC12).
 *
 * Gỡ văn bản **rút theo** mọi FAQ dẫn xuất từ nó. Con số "sẽ rút N" đọc từ
 * `GET /kb/documents/{id}/dependents` — đúng cái cascade sẽ tác động; sau khi làm, hiện số
 * THẬT đã rút (`result.retracted_faq`), không tự đếm lại.
 *
 * Đi `POST /kb/documents/{id}/remove` với **lý do bắt buộc** + `row_version`. v2 (mockup
 * mục 2): KHÔNG còn "Ngừng hiệu lực" — muốn kết thúc hiệu lực thì Sửa ngày hiệu lực.
 */
import { useId, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { kbApi } from "@/lib/kbApi";
import type { KbDocument } from "@/lib/kbTypes";
import type { KbDocumentLifecycleFields } from "@/lib/kbDocTypes";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import { DOC_TEXTAREA_CLS, REASON_MAX, docWriteError } from "@/components/kb/DocLifecycleShared";
import { Button, ErrorNote, Spinner } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";

export function DocumentRetireDialog({
  doc, onClose, onChanged,
}: {
  doc: KbDocument & KbDocumentLifecycleFields;
  onClose: () => void;
  /** Gọi sau khi gỡ xong hoặc khi 409 `STALE_VERSION` (nơi gọi tải lại hàng). */
  onChanged?: () => void;
}) {
  const qc = useQueryClient();
  const reasonId = useId();
  const [error, setError] = useState("");
  const [reason, setReason] = useState("");
  const [done, setDone] = useState<number | null>(null);

  const dependents = useQuery({
    queryKey: ["kb", "documents", doc.id, "dependents"],
    queryFn: () => kbApi.documentDependents(doc.id),
  });

  const act = useMutation({
    mutationFn: async (): Promise<number> => {
      const out = await kbLifecycleApi.removeDocument(doc.id, {
        reason: reason.trim(), row_version: doc.row_version ?? 0,
      });
      return out.result.retracted_faq?.length ?? 0;
    },
    onMutate: () => setError(""),
    onSuccess: (retracted) => {
      // Số THẬT đã rút, do backend trả (R-2) — FE không đếm lại.
      setDone(retracted);
      qc.invalidateQueries({ queryKey: ["kb", "documents"] });
      qc.invalidateQueries({ queryKey: ["kb", "faq"] });
      qc.invalidateQueries({ queryKey: ["kb", "warnings"] });
      onChanged?.();
    },
    onError: (err) => {
      const out = docWriteError(err, "Không gỡ được văn bản — vui lòng thử lại.");
      setError(out.message);
      if (out.stale) onChanged?.();
    },
  });

  const published = dependents.data?.faq_published ?? 0;

  return (
    <Modal
      open
      onClose={onClose}
      title="Gỡ văn bản"
      footer={
        done == null ? (
          <>
            <Button variant="ghost" onClick={onClose}>Huỷ</Button>
            <Button
              variant="danger"
              onClick={() => act.mutate()}
              disabled={act.isPending || !reason.trim()}
            >
              {act.isPending ? "Đang thực hiện…" : "Gỡ văn bản"}
            </Button>
          </>
        ) : (
          <Button onClick={onClose}>Đóng</Button>
        )
      }
    >
      <div className="flex flex-col gap-3 text-sm text-ink">
        <p>
          <span className="font-semibold">{doc.doc_code ? `${doc.doc_code} · ` : ""}{doc.title}</span>
          <span className="text-muted"> · #{doc.id}</span>
        </p>

        {done == null ? (
          <>
            <p className="text-muted">
              Văn bản sẽ không còn được dùng để trả lời. Bản ghi vẫn xem được ở màn quản trị (gỡ là xoá mềm).
            </p>

            {dependents.isLoading && <Spinner label="Đang kiểm các câu hỏi đáp liên quan…" />}
            {dependents.isError && (
              <ErrorNote message="Không đọc được số câu hỏi đáp liên quan — vẫn thực hiện được, nhưng bạn sẽ không biết trước sẽ rút bao nhiêu." />
            )}
            {dependents.data && (
              <div className="rounded-xl bg-card-2 px-3 py-2">
                {published > 0 ? (
                  <p className="font-semibold text-status-warn">
                    Sẽ rút {published} câu hỏi đáp đang phục vụ nhân viên.
                  </p>
                ) : (
                  <p className="text-muted">Không có câu hỏi đáp nào đang phục vụ bị ảnh hưởng.</p>
                )}
                <p className="mt-1 text-xs text-muted">
                  Tổng {dependents.data.faq_total} câu hỏi đáp dẫn xuất
                  {dependents.data.facts > 0 ? ` · ${dependents.data.facts} dữ kiện` : ""} từ văn bản này.
                </p>
              </div>
            )}
            <div>
              <label htmlFor={reasonId} className="text-xs font-medium text-ink">
                Lý do gỡ <span className="text-status-err">(bắt buộc)</span>
              </label>
              <textarea
                id={reasonId}
                className={DOC_TEXTAREA_CLS}
                rows={3}
                value={reason}
                maxLength={REASON_MAX}
                onChange={(e) => setReason(e.target.value)}
              />
            </div>
            {error && <ErrorNote message={error} />}
          </>
        ) : (
          <div className="rounded-xl bg-status-ok-bg px-3 py-2 text-status-ok" role="status">
            {done > 0
              ? `Đã thực hiện — rút ${done} câu hỏi đáp dẫn xuất từ văn bản này.`
              : "Đã thực hiện — không có câu hỏi đáp nào bị rút."}
          </div>
        )}
      </div>
    </Modal>
  );
}
