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
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { kbApi } from "@/lib/kbApi";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import type { KbDocument } from "@/lib/kbTypes";
import type { KbDocumentPatch } from "@/lib/kbDocTypes";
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

/** `YYYY-MM-DD` theo giờ địa phương của người đang bấm (ngày họ thấy trên màn). */
function today(): string {
  const d = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

export function DocumentRetireDialog({
  doc, mode, onClose,
}: { doc: KbDocument; mode: RetireMode; onClose: () => void }) {
  const qc = useQueryClient();
  const [error, setError] = useState("");
  const [done, setDone] = useState<number | null>(null);
  const copy = COPY[mode];

  const dependents = useQuery({
    queryKey: ["kb", "documents", doc.id, "dependents"],
    queryFn: () => kbApi.documentDependents(doc.id),
  });

  const act = useMutation({
    mutationFn: () => {
      const body: KbDocumentPatch =
        mode === "archive" ? { status: "archived" } : { effective_to: today() };
      return kbApi.patchDocument(doc.id, body);
    },
    onMutate: () => setError(""),
    onSuccess: (result) => {
      // Số THẬT đã rút, do backend trả (R-2) — FE không đếm lại.
      setDone(result.retracted_faq_ids?.length ?? 0);
      qc.invalidateQueries({ queryKey: ["kb", "documents"] });
      qc.invalidateQueries({ queryKey: ["kb", "faq"] });
    },
    onError: (err) => setError(faqErrorMessage(err, "Không thực hiện được — vui lòng thử lại.")),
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
            <Button variant="danger" onClick={() => act.mutate()} disabled={act.isPending}>
              {act.isPending ? "Đang thực hiện…" : copy.action}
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
            <p className="text-muted">{copy.what}</p>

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
