/**
 * Màn CHI TIẾT một văn bản (spec kb-feedback-wave **R-10**, #6/#7).
 *
 * Ba việc HR cần làm trên cùng một văn bản, nên để cùng một chỗ, chia 3 mục:
 *  - **Thông tin** — số thô về mức độ xử lý + sửa danh mục / cho tải / link ngoài;
 *  - **Bản gốc** — xem trước tệp đã nạp (không phải tải về mới xem được);
 *  - **Nội dung đã trích** — chữ Tím thật sự dẫn được, theo mục.
 *
 * Gọi `GET /kb/documents/{id}` thay vì dùng dòng của bảng: chỉ bản chi tiết có
 * `processing` (số đoạn / số mục / số FAQ), và đó là thứ phân biệt "Sẵn dùng" với
 * "sẵn dùng nhưng chưa trích được chữ nào".
 *
 * Văn bản theo vòng đời (spec kb-doc-faq-lifecycle R-11..R-13, R-22): thao tác là
 * `DocumentLifecycleActions` dạng ĐẦY ĐỦ (nút theo `allowed_actions` + banner cutover hoãn +
 * cảnh báo trùng, chỉ chi tiết mới có). Văn bản trước vòng đời giữ "Ngừng hiệu lực / Gỡ".
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Ban, Trash2 } from "lucide-react";
import { kbApi } from "@/lib/kbApi";
import { cn } from "@/lib/format";
import { audienceLabel, docStatusLabel, effectiveWindow, processingLabel } from "@/lib/kbLabels";
import type { KbDocument } from "@/lib/kbTypes";
import type { KbCategory } from "@/lib/kbDocTypes";
import { DocumentLifecycleActions } from "@/components/kb/DocLifecycleActions";
import { Badge, Button, Card, ErrorNote, Spinner } from "@/components/ui";
import { DocumentContentView } from "@/components/kb/DocumentContentView";
import { DocumentMetaForm } from "@/components/kb/DocumentMetaForm";
import { DocumentRetireDialog, type RetireMode } from "@/components/kb/DocumentRetireDialog";
import { DocumentSourcePreview } from "@/components/kb/DocumentSourcePreview";

const SECTIONS = [
  { id: "meta", label: "Thông tin" },
  { id: "source", label: "Bản gốc" },
  { id: "content", label: "Nội dung đã trích" },
] as const;

type SectionId = (typeof SECTIONS)[number]["id"];

function ProcessingNumbers({ doc }: { doc: KbDocument }) {
  const p = doc.processing;
  if (!p) return null;
  return (
    <dl className="grid grid-cols-2 gap-x-6 gap-y-1 text-xs text-muted sm:grid-cols-4">
      <div><dt className="inline">Đoạn trích dẫn được: </dt><dd className="inline text-ink">{p.chunk_count}</dd></div>
      <div><dt className="inline">Mục: </dt><dd className="inline text-ink">{p.section_count}</dd></div>
      <div><dt className="inline">Câu hỏi đáp đã duyệt: </dt><dd className="inline text-ink">{p.faq_published}</dd></div>
      <div><dt className="inline">Chờ duyệt: </dt><dd className="inline text-ink">{p.faq_candidate}</dd></div>
    </dl>
  );
}

export function DocumentDetailPanel({
  documentId, categories, onBack,
}: { documentId: number; categories: KbCategory[]; onBack: () => void }) {
  const [section, setSection] = useState<SectionId>("meta");
  const [retire, setRetire] = useState<RetireMode | null>(null);

  const detail = useQuery({
    queryKey: ["kb", "documents", documentId, "detail"],
    queryFn: () => kbApi.getDocument(documentId),
  });

  const doc = detail.data;
  const status = docStatusLabel(doc?.status);
  const progress = doc ? processingLabel(doc) : null;

  return (
    <Card className="flex flex-col gap-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <Button variant="ghost" className="mb-2 px-2 py-1 text-xs" onClick={onBack}>
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Về danh sách
          </Button>
          <h3 className="text-base font-semibold text-ink">
            {doc ? doc.title : `Văn bản #${documentId}`}
          </h3>
          <p className="mt-0.5 text-xs text-muted">
            {doc?.display_code || `#${documentId}`}
            {doc?.doc_code ? ` · ${doc.doc_code}` : ""}
            {doc?.version != null ? ` · bản ${doc.version}` : ""}
            {doc?.category_label ? ` · ${doc.category_label}` : " · chưa phân loại"}
          </p>
        </div>
        {doc && doc.lifecycle_status == null && doc.status !== "archived" && (
          <div className="flex shrink-0 flex-wrap gap-2">
            <Button
              variant="ghost"
              className="px-3 py-1.5 text-xs"
              onClick={() => setRetire("expire")}
              aria-label={`Ngừng hiệu lực văn bản: ${doc.title}`}
            >
              <Ban className="h-3.5 w-3.5" aria-hidden="true" />
              Ngừng hiệu lực
            </Button>
            <Button
              variant="ghost"
              className="px-3 py-1.5 text-xs"
              onClick={() => setRetire("archive")}
              aria-label={`Gỡ văn bản: ${doc.title}`}
            >
              <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
              Gỡ văn bản
            </Button>
          </div>
        )}
      </div>

      {detail.isLoading && <Spinner label="Đang tải văn bản…" />}
      {detail.isError && (
        <ErrorNote message="Không tải được văn bản này — có thể nó thuộc đơn vị khác hoặc đã bị xoá." />
      )}

      {doc && (
        <>
          {doc.lifecycle_status != null && (
            <DocumentLifecycleActions doc={doc} onChanged={() => void detail.refetch()} />
          )}
          <div className="flex flex-wrap items-center gap-2">
            <Badge className={status.cls}>{status.text}</Badge>
            {progress && <Badge className={progress.cls}>{progress.text}</Badge>}
            <span className="text-xs text-muted">{effectiveWindow(doc.effective_from, doc.effective_to)}</span>
            <span className="text-xs text-muted">· {audienceLabel(doc.audience)}</span>
            {doc.allow_download && <Badge className="bg-status-info-bg text-status-info">Cho tải về</Badge>}
          </div>

          <ProcessingNumbers doc={doc} />

          <div role="tablist" aria-label="Phần của văn bản" className="flex gap-1 overflow-x-auto">
            {SECTIONS.map((s) => (
              <button
                key={s.id}
                type="button"
                role="tab"
                id={`kb-doc-tab-${s.id}`}
                aria-selected={section === s.id}
                aria-controls={`kb-doc-panel-${s.id}`}
                onClick={() => setSection(s.id)}
                className={cn(
                  "shrink-0 rounded-xl px-3 py-1.5 text-xs font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                  section === s.id ? "bg-gradient-ai text-on-ai" : "bg-card-2 text-muted hover:text-ink",
                )}
              >
                {s.label}
              </button>
            ))}
          </div>

          <div role="tabpanel" id={`kb-doc-panel-${section}`} aria-labelledby={`kb-doc-tab-${section}`}>
            {section === "meta" && <DocumentMetaForm doc={doc} categories={categories} />}
            {section === "source" && <DocumentSourcePreview doc={doc} />}
            {section === "content" && <DocumentContentView documentId={doc.id} />}
          </div>

          {retire && (
            <DocumentRetireDialog doc={doc} mode={retire} onClose={() => setRetire(null)} />
          )}
        </>
      )}
    </Card>
  );
}
