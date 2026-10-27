/**
 * Hộp xác nhận GỠ / NGỪNG HIỆU LỰC một văn bản (spec kb-feedback-wave **R-2**, #14).
 *
 * Vì sao phải có hộp này: gỡ văn bản **rút theo** mọi FAQ dẫn xuất từ nó (backend
 * cascade trong `update_document`). Trước đây màn quản trị gỡ im lặng, nên người
 * làm không biết mình vừa rút mấy câu trả lời nhanh đang phục vụ nhân viên.
 *
 * Con số "sẽ rút N" đọc từ `GET /kb/documents/{id}/dependents` — chính cái mà
 * cascade sẽ tác động (backend có test chốt hai số khớp nhau), nên đây là lời hứa
 * giữ được, không phải phỏng đoán của FE. Sau khi làm, hiện số THẬT đã rút từ
 * `retracted_faq_ids` của response — không tự đếm lại.
 *
 * **Văn bản theo vòng đời** (spec kb-doc-faq-lifecycle UC5/UC12, `lifecycle_status`
 * khác null): PATCH bị server từ chối (409 `USE_LIFECYCLE_ROUTE`), nên hộp này đi
 * `POST /kb/documents/{id}/remove` với **lý do bắt buộc** + `row_version`. "Ngừng
 * hiệu lực hôm nay" không áp cho văn bản theo vòng đời (BR-07: ngày hết hiệu lực phải
 * sau hôm nay) — hộp nói rõ và chỉ sang "Sửa ngày".
 */
import { useId, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { kbApi } from "@/lib/kbApi";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import type { KbDocument } from "@/lib/kbTypes";
import type { KbDocumentLifecycleFields, KbDocumentPatch } from "@/lib/kbDocTypes";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import { DOC_TEXTAREA_CLS, REASON_MAX, docWriteError, todayLocal } from "@/components/kb/DocLifecycleShared";
import { Button, ErrorNote, Spinner } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";

/** `archive` = gỡ hẳn (soft-delete) · `expire` = đóng cửa sổ hiệu lực hôm nay. */
export type RetireMode = "archive" | "expire";

const COPY: Record<RetireMode, { title: string; action: string; what: string }> = {
  archive: {
    title: "Gỡ văn bản",
    action: "Gỡ văn bản",
    what: "Văn bản sẽ không còn được dùng để trả lời. Bản ghi vẫn xem được ở màn quản trị (gỡ là xoá mềm).",
  },
  expire: {
    title: "Ngừng hiệu lực văn bản",
    action: "Ngừng hiệu lực hôm nay",
    what: "Văn bản được đánh dấu hết hiệu lực từ hôm nay, nên không còn là căn cứ trả lời cho các câu hỏi hiện tại.",
  },
};

export function DocumentRetireDialog({
  doc, mode, onClose, onChanged,
}: {
  doc: KbDocument & KbDocumentLifecycleFields;
  mode: RetireMode;
  onClose: () => void;
  /** Gọi sau khi gỡ xong hoặc khi 409 `STALE_VERSION` (nơi gọi tải lại hàng). */
  onChanged?: () => void;
}) {
  const qc = useQueryClient();
  const reasonId = useId();
  const [error, setError] = useState("");
  const [reason, setReason] = useState("");
  const [done, setDone] = useState<number | null>(null);
  const managed = doc.lifecycle_status != null;
  const copy = COPY[managed ? "archive" : mode];
  const expireBlocked = managed && mode === "expire";

  const dependents = useQuery({
    queryKey: ["kb", "documents", doc.id, "dependents"],
    queryFn: () => kbApi.documentDependents(doc.id),
  });

  const act = useMutation({
    mutationFn: async (): Promise<number> => {
      if (managed) {
        const out = await kbLifecycleApi.removeDocument(doc.id, {
          reason: reason.trim(), row_version: doc.row_version ?? 0,
        });
        return out.result.retracted_faq?.length ?? 0;
      }
      const body: KbDocumentPatch =
        mode === "archive" ? { status: "archived" } : { effective_to: todayLocal() };
      const result = await kbApi.patchDocument(doc.id, body);
      return result.retracted_faq_ids?.length ?? 0;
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
      const out = managed
        ? docWriteError(err, "Không gỡ được văn bản — vui lòng thử lại.")
        : { message: faqErrorMessage(err, "Không thực hiện được — vui lòng thử lại."), stale: false };
      setError(out.message);
      if (out.stale) onChanged?.();
    },
  });

  const published = dependents.data?.faq_published ?? 0;

  return (
    <Modal
      open
      onClose={onClose}
      title={copy.title}
      footer={
        done == null ? (
          <>
            <Button variant="ghost" onClick={onClose}>Huỷ</Button>
            {!expireBlocked && (
              <Button
                variant="danger"
                onClick={() => act.mutate()}
                disabled={act.isPending || (managed && !reason.trim())}
              >
                {act.isPending ? "Đang thực hiện…" : copy.action}
              </Button>
            )}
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
            {expireBlocked ? (
              <p className="text-muted">
                Văn bản này theo vòng đời: hết hiệu lực theo ngày đã khai. Dùng “Sửa ngày” để đặt
                ngày hết hiệu lực (phải sau hôm nay), hoặc “Gỡ văn bản” để gỡ ngay.
              </p>
            ) : (
              <p className="text-muted">{copy.what}</p>
            )}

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
            {managed && !expireBlocked && (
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
            )}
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
