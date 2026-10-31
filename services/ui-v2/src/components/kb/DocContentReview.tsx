/**
 * Tab con "Nội dung đã trích" của trang chi tiết (spec kb-doc-faq-lifecycle v2 R-30): NƠI
 * DUY NHẤT duyệt / từ chối OCR — bộ nút đặt ngay trên chữ đã trích để người duyệt đọc nội
 * dung trước khi quyết định. Nút = `allowed_actions` của hàng (server: Cấp 1 / Cấp 2 cùng
 * phòng ban, OQ-14). Không có quyền thì chỉ xem chữ.
 */
import type { KbLifecycleDocumentDetail } from "@/lib/kbDocTypes";
import { canReviewOcr } from "@/lib/kbDocLabels";
import { DocumentContentView } from "@/components/kb/DocumentContentView";
import { OcrReviewActions } from "@/components/kb/OcrReviewActions";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  section: { id: "kb.doc-content-review.section", defaultMessage: "Duyệt OCR", description: "aria-label" },
  hint: { id: "kb.doc-content-review.hint", defaultMessage: "Đối chiếu chữ đã trích bên dưới với bản scan (tab “Bản gốc”), nhất là số tiền và ngày tháng. AI sinh FAQ từ chữ này sau khi duyệt OCR.", description: "Hướng dẫn duyệt OCR" },
});

export function DocContentReview({ doc, onChanged }: {
  doc: KbLifecycleDocumentDetail;
  onChanged: () => void;
}) {
  const allowed = doc.allowed_actions ?? [];
  return (
    <div className="flex flex-col gap-3">
      {canReviewOcr(doc) && (
        <section aria-label={t(MSG.section)} data-testid="doc-ocr-review"
          className="flex flex-col gap-2 rounded-xl border border-line bg-status-warn-bg/40 px-3 py-2">
          <p className="text-xs text-ink">
            {t(MSG.hint)}
          </p>
          <OcrReviewActions
            documentId={doc.id}
            title={doc.title}
            lifecycle={{
              rowVersion: doc.row_version ?? 0,
              effectiveTo: doc.effective_to,
              allowed: {
                approve: allowed.includes("ocr_approve"),
                reject: allowed.includes("ocr_reject"),
                edit: allowed.includes("ocr_edit"),
              },
              onChanged,
            }}
          />
        </section>
      )}
      <DocumentContentView documentId={doc.id} />
    </div>
  );
}
