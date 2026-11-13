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
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  error: { id: "kb.document-retire-dialog.error", defaultMessage: "Không gỡ được văn bản — vui lòng thử lại.", description: "Lỗi" },
  title: { id: "kb.document-retire-dialog.title", defaultMessage: "Gỡ văn bản", description: "Tiêu đề" },
  cancel: { id: "kb.document-retire-dialog.cancel", defaultMessage: "Huỷ", description: "Nút" },
  working: { id: "kb.document-retire-dialog.working", defaultMessage: "Đang thực hiện…", description: "Đang chạy" },
  submit: { id: "kb.document-retire-dialog.submit", defaultMessage: "Gỡ văn bản", description: "Nút" },
  close: { id: "kb.document-retire-dialog.close", defaultMessage: "Đóng", description: "Nút" },
  note: { id: "kb.document-retire-dialog.note", defaultMessage: "Văn bản sẽ không còn được dùng để trả lời. Bản ghi vẫn xem được ở màn quản trị (gỡ là xoá mềm).", description: "Ghi chú" },
  checking: { id: "kb.document-retire-dialog.checking", defaultMessage: "Đang kiểm các câu hỏi đáp liên quan…", description: "Spinner" },
  depsError: { id: "kb.document-retire-dialog.deps-error", defaultMessage: "Không đọc được số câu hỏi đáp liên quan — vẫn thực hiện được, nhưng bạn sẽ không biết trước sẽ rút bao nhiêu.", description: "Lỗi" },
  willRetract: { id: "kb.document-retire-dialog.will-retract", defaultMessage: "Sẽ rút {n} câu hỏi đáp đang phục vụ nhân viên.", description: "Cảnh báo" },
  noneAffected: { id: "kb.document-retire-dialog.none-affected", defaultMessage: "Không có câu hỏi đáp nào đang phục vụ bị ảnh hưởng.", description: "Không ảnh hưởng" },
  total: { id: "kb.document-retire-dialog.total", defaultMessage: "Tổng {n} câu hỏi đáp dẫn xuất{facts} từ văn bản này.", description: "Tổng dẫn xuất; {facts} = hậu tố dữ kiện" },
  facts: { id: "kb.document-retire-dialog.facts", defaultMessage: " · {n} dữ kiện", description: "Hậu tố dữ kiện" },
  reason: { id: "kb.document-retire-dialog.reason", defaultMessage: "Lý do gỡ", description: "Nhãn" },
  required: { id: "kb.document-retire-dialog.required", defaultMessage: "(bắt buộc)", description: "Đánh dấu" },
  done: { id: "kb.document-retire-dialog.done", defaultMessage: "Đã thực hiện — rút {n} câu hỏi đáp dẫn xuất từ văn bản này.", description: "Kết quả" },
  doneNone: { id: "kb.document-retire-dialog.done-none", defaultMessage: "Đã thực hiện — không có câu hỏi đáp nào bị rút.", description: "Kết quả" },
});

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
      const out = docWriteError(err, t(MSG.error));
      setError(out.message);
      if (out.stale) onChanged?.();
    },
  });

  const published = dependents.data?.faq_published ?? 0;

  return (
    <Modal
      open
      onClose={onClose}
      title={t(MSG.title)}
      footer={
        done == null ? (
          <>
            <Button variant="ghost" onClick={onClose}>{t(MSG.cancel)}</Button>
            <Button
              variant="danger"
              onClick={() => act.mutate()}
              disabled={act.isPending || !reason.trim()}
            >
              {act.isPending ? t(MSG.working) : t(MSG.submit)}
            </Button>
          </>
        ) : (
          <Button onClick={onClose}>{t(MSG.close)}</Button>
        )
      }
    >
      <div className="flex flex-col gap-3 text-sm text-ink">
        <p>
          <span className="font-semibold" data-i18n="user-content">{doc.doc_code ? `${doc.doc_code} · ` : ""}{doc.title}</span>
          <span className="text-muted"> · #{doc.id}</span>
        </p>

        {done == null ? (
          <>
            <p className="text-muted">
              {t(MSG.note)}
            </p>

            {dependents.isLoading && <Spinner label={t(MSG.checking)} />}
            {dependents.isError && (
              <ErrorNote message={t(MSG.depsError)} />
            )}
            {dependents.data && (
              <div className="rounded-xl bg-card-2 px-3 py-2">
                {published > 0 ? (
                  <p className="font-semibold text-status-warn">
                    {t(MSG.willRetract, { n: published })}
                  </p>
                ) : (
                  <p className="text-muted">{t(MSG.noneAffected)}</p>
                )}
                <p className="mt-1 text-xs text-muted">
                  {t(MSG.total, {
                    n: dependents.data.faq_total,
                    facts: dependents.data.facts > 0 ? t(MSG.facts, { n: dependents.data.facts }) : "",
                  })}
                </p>
              </div>
            )}
            <div>
              <label htmlFor={reasonId} className="text-xs font-medium text-ink">
                {t(MSG.reason)} <span className="text-status-err">{t(MSG.required)}</span>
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
              ? t(MSG.done, { n: done })
              : t(MSG.doneNone)}
          </div>
        )}
      </div>
    </Modal>
  );
}
