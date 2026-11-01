/**
 * Nội dung ĐÃ TRÍCH XUẤT của một văn bản, theo mục (spec kb-feedback-wave **R-10**, #6).
 *
 * Đây là chữ mà retrieval thật sự trích dẫn được (sau parse + redaction), nên nó
 * trả lời đúng câu hỏi hay gặp nhất của HR: "vì sao Tím nói vậy / vì sao Tím không
 * thấy chỗ này". Trước đây không có bề mặt nào xem được, nên mọi tranh luận về
 * chất lượng câu trả lời phải đoán.
 *
 * Phân trang theo MỤC (`limit`/`offset` của `/content`) chứ không tải cả văn bản:
 * một nội quy lao động có hàng trăm mục.
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { kbApi } from "@/lib/kbApi";
import { Button, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { Linkify } from "@/components/kb/Linkify";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  loading: { id: "kb.document-content-view.loading", defaultMessage: "Đang tải nội dung đã trích…", description: "Spinner" },
  error: { id: "kb.document-content-view.error", defaultMessage: "Không tải được nội dung đã trích — có thể bạn thiếu quyền kb.admin.", description: "Lỗi" },
  emptyTitle: { id: "kb.document-content-view.empty-title", defaultMessage: "Chưa trích được chữ nào", description: "Rỗng" },
  emptyHint: { id: "kb.document-content-view.empty-hint", defaultMessage: "Văn bản chưa được xử lý xong, hoặc là PDF scan chưa qua OCR — Tím không thể dẫn gì từ văn bản này.", description: "Rỗng" },
  summary: { id: "kb.document-content-view.summary", defaultMessage: "{total} mục · {chunks} đoạn trích dẫn được. Đang xem mục {from}–{to}.", description: "Tóm tắt" },
  untitled: { id: "kb.document-content-view.untitled", defaultMessage: "(mục không có tiêu đề)", description: "Mục không tiêu đề" },
  chunks: { id: "kb.document-content-view.chunks", defaultMessage: "#{id} · {n} đoạn", description: "Mã mục + số đoạn" },
  noText: { id: "kb.document-content-view.no-text", defaultMessage: "(mục này không có chữ)", description: "Mục rỗng" },
  prevAria: { id: "kb.document-content-view.prev-aria", defaultMessage: "Xem các mục trước", description: "aria-label" },
  prev: { id: "kb.document-content-view.prev", defaultMessage: "Trước", description: "Nút" },
  nextAria: { id: "kb.document-content-view.next-aria", defaultMessage: "Xem các mục sau", description: "aria-label" },
  next: { id: "kb.document-content-view.next", defaultMessage: "Sau", description: "Nút" },
});

/** Số mục mỗi trang — đủ đọc một lượt, không dựng tường chữ. */
const PAGE_SIZE = 10;

export function DocumentContentView({ documentId }: { documentId: number }) {
  const [offset, setOffset] = useState(0);

  const page = useQuery({
    queryKey: ["kb", "documents", documentId, "content", offset],
    queryFn: () => kbApi.documentContent(documentId, { limit: PAGE_SIZE, offset }),
  });

  if (page.isLoading) return <Spinner label={t(MSG.loading)} />;
  if (page.isError) {
    return <ErrorNote message={t(MSG.error)} />;
  }

  const data = page.data;
  const sections = data?.sections ?? [];
  const total = data?.total ?? 0;

  if (total === 0) {
    return (
      <EmptyState
        title={t(MSG.emptyTitle)}
        hint={t(MSG.emptyHint)}
      />
    );
  }

  const from = offset + 1;
  const to = offset + sections.length;

  return (
    <div className="flex flex-col gap-3">
      <p className="text-xs text-muted">
        {t(MSG.summary, { total, chunks: data?.chunk_total ?? 0, from, to })}
      </p>

      <ol className="flex flex-col gap-2">
        {sections.map((s) => (
          <li key={s.section_id} className="rounded-xl border border-line-soft bg-card-2 p-3">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <p className="text-sm font-semibold text-ink" data-i18n="user-content">{s.section_path || t(MSG.untitled)}</p>
              <span className="text-xs text-muted">
                {t(MSG.chunks, { id: s.section_id, n: s.chunk_count })}
              </span>
            </div>
            <p className="mt-1.5 max-h-56 scrollbar-ui overflow-auto whitespace-pre-wrap break-words text-xs leading-5 text-ink" data-i18n="user-content">
              {/* R-14: URL in trong văn bản cũng phải bấm được ở màn quản trị. */}
              <Linkify text={s.text || t(MSG.noText)} />
            </p>
          </li>
        ))}
      </ol>

      {total > PAGE_SIZE && (
        <div className="flex items-center gap-2">
          <Button
            variant="ghost"
            className="px-3 py-1.5 text-xs"
            disabled={offset === 0}
            onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
            aria-label={t(MSG.prevAria)}
          >
            <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
            {t(MSG.prev)}
          </Button>
          <Button
            variant="ghost"
            className="px-3 py-1.5 text-xs"
            disabled={to >= total}
            onClick={() => setOffset(offset + PAGE_SIZE)}
            aria-label={t(MSG.nextAria)}
          >
            {t(MSG.next)}
            <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
          </Button>
        </div>
      )}
    </div>
  );
}
