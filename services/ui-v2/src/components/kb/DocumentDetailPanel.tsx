/**
 * Trang CHI TIẾT một văn bản (spec kb-doc-faq-lifecycle v2 **R-49**, R-29, R-30; nền
 * kb-feedback-wave R-10).
 *
 *  - Đầu trang: thao tác (`DocumentLifecycleActions`, tập nút = `allowed_actions`), tên + mã,
 *    tóm tắt (`DocDetailSummary`: trạng thái, tra cứu, "Xử lý một phần", cảnh báo) và số liệu
 *    (`DocDetailStats`: FAQ theo trạng thái, Huỷ bởi Cấp 1 / Cấp 2 tách riêng, thêm lẻ, tỷ lệ huỷ).
 *  - 3 tab con **Thông tin / Bản gốc / Nội dung đã trích**; tab đang mở đi trên URL
 *    (`?doc_view=`) để "Đọc nội dung để duyệt OCR" ở danh sách mở thẳng tab đó.
 *  - Duyệt / từ chối OCR CHỈ ở tab "Nội dung đã trích" (`DocContentReview`, R-30).
 *  - v2: bỏ "Ngừng hiệu lực" (dùng Gỡ văn bản hoặc Sửa ngày hiệu lực).
 *
 * Gọi `GET /kb/documents/{id}`: chỉ bản chi tiết có `processing` + `duplicate_warnings`.
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { kbApi } from "@/lib/kbApi";
import { cn } from "@/lib/format";
import type { KbCategory } from "@/lib/kbDocTypes";
import { DOC_VIEWS, type DocView } from "@/lib/kbDocLabels";
import { Button, Card, ErrorNote, Spinner } from "@/components/ui";
import { DocumentLifecycleActions } from "@/components/kb/DocLifecycleActions";
import { DocContentReview } from "@/components/kb/DocContentReview";
import { DocDetailStats } from "@/components/kb/DocDetailStats";
import { DocDetailSummary } from "@/components/kb/DocDetailSummary";
import { DocumentMetaForm } from "@/components/kb/DocumentMetaForm";
import { DocumentSourcePreview } from "@/components/kb/DocumentSourcePreview";
import { FaqEditDialog } from "@/components/kb/FaqEditDialog";
import { defineMessages, t } from "@/lib/i18n";
import { TAB_STRIP_CLASS, useTabStrip } from "@/lib/useTabStrip";

const MSG = defineMessages({
  back: { id: "kb.document-detail-panel.back", defaultMessage: "Về danh sách", description: "Nút" },
  docN: { id: "kb.document-detail-panel.doc-n", defaultMessage: "Văn bản #{id}", description: "Tên thay thế" },
  rev: { id: "kb.document-detail-panel.rev", defaultMessage: " · bản {n}", description: "Hậu tố" },
  noCategory: { id: "kb.document-detail-panel.no-category", defaultMessage: " · chưa phân loại", description: "Hậu tố" },
  ocr: { id: "kb.document-detail-panel.ocr", defaultMessage: " · ảnh / OCR", description: "Hậu tố" },
  loading: { id: "kb.document-detail-panel.loading", defaultMessage: "Đang tải văn bản…", description: "Spinner" },
  error: { id: "kb.document-detail-panel.error", defaultMessage: "Không tải được văn bản này — có thể nó thuộc pháp nhân khác hoặc đã bị xoá.", description: "Lỗi" },
  tabs: { id: "kb.document-detail-panel.tabs", defaultMessage: "Phần của văn bản", description: "aria-label" },
});

export function DocumentDetailPanel({ documentId, categories, view, onView, onBack }: {
  documentId: number;
  categories: KbCategory[];
  view: DocView;
  onView: (view: DocView) => void;
  onBack: () => void;
}) {
  const tabStripRef = useTabStrip();
  const [adding, setAdding] = useState(false);
  const detail = useQuery({
    queryKey: ["kb", "documents", documentId, "detail"],
    queryFn: () => kbApi.getDocument(documentId),
  });
  const doc = detail.data;
  const reload = () => void detail.refetch();

  return (
    <Card className="flex flex-col gap-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <Button variant="ghost" className="mb-2 px-2 py-1 text-xs" onClick={onBack}>
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            {t(MSG.back)}
          </Button>
          <h3 className="text-base font-semibold text-ink" data-i18n="user-content">{doc ? doc.title : t(MSG.docN, { id: documentId })}</h3>
          <p className="mt-0.5 text-xs text-muted">
            <span className="font-mono">{doc?.display_code || `#${documentId}`}</span>
            {doc?.doc_code ? ` · ${doc.doc_code}` : ""}
            {doc?.file_revision != null ? t(MSG.rev, { n: doc.file_revision }) : ""}
            {doc?.category_label ? ` · ${doc.category_label}` : t(MSG.noCategory)}
            {doc?.provenance === "ocr" ? t(MSG.ocr) : ""}
          </p>
        </div>
      </div>

      {detail.isLoading && <Spinner label={t(MSG.loading)} />}
      {detail.isError && (
        <ErrorNote message={t(MSG.error)} />
      )}

      {doc && (
        <>
          <DocumentLifecycleActions
            doc={doc}
            onChanged={reload}
            onReadOcr={view === "content" ? undefined : () => onView("content")}
            onAddFaq={() => setAdding(true)}
          />
          <DocDetailSummary doc={doc} />
          <DocDetailStats doc={doc} />

          <div ref={tabStripRef} role="tablist" aria-label={t(MSG.tabs)} className={`flex gap-1 ${TAB_STRIP_CLASS}`}>
            {DOC_VIEWS.map((s) => (
              <button key={s.id} type="button" role="tab" id={`kb-doc-tab-${s.id}`}
                aria-selected={view === s.id} aria-controls={`kb-doc-panel-${s.id}`}
                onClick={() => onView(s.id)}
                className={cn(
                  "shrink-0 rounded-xl px-3 py-1.5 text-xs font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                  view === s.id ? "bg-gradient-ai text-on-ai" : "bg-card-2 text-muted hover:text-ink",
                )}>
                {s.label}
              </button>
            ))}
          </div>

          <div role="tabpanel" id={`kb-doc-panel-${view}`} aria-labelledby={`kb-doc-tab-${view}`}>
            {view === "info" && <DocumentMetaForm doc={doc} categories={categories} />}
            {view === "source" && <DocumentSourcePreview doc={doc} />}
            {view === "content" && <DocContentReview doc={doc} onChanged={reload} />}
          </div>

          {adding && (
            <FaqEditDialog faqId={null} defaultDocumentId={doc.id} onClose={() => setAdding(false)} />
          )}
        </>
      )}
    </Card>
  );
}
