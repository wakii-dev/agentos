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

/** Số mục mỗi trang — đủ đọc một lượt, không dựng tường chữ. */
const PAGE_SIZE = 10;

export function DocumentContentView({ documentId }: { documentId: number }) {
  const [offset, setOffset] = useState(0);

  const page = useQuery({
    queryKey: ["kb", "documents", documentId, "content", offset],
    queryFn: () => kbApi.documentContent(documentId, { limit: PAGE_SIZE, offset }),
  });

  if (page.isLoading) return <Spinner label="Đang tải nội dung đã trích…" />;
  if (page.isError) {
    return <ErrorNote message="Không tải được nội dung đã trích — có thể bạn thiếu quyền kb.admin." />;
  }

  const data = page.data;
  const sections = data?.sections ?? [];
  const total = data?.total ?? 0;

  if (total === 0) {
    return (
      <EmptyState
        title="Chưa trích được chữ nào"
        hint="Văn bản chưa được xử lý xong, hoặc là PDF scan chưa qua OCR — Tím không thể dẫn gì từ văn bản này."
      />
    );
  }

  const from = offset + 1;
  const to = offset + sections.length;

  return (
    <div className="flex flex-col gap-3">
      <p className="text-xs text-muted">
        {total} mục · {data?.chunk_total ?? 0} đoạn trích dẫn được. Đang xem mục {from}–{to}.
      </p>

      <ol className="flex flex-col gap-2">
        {sections.map((s) => (
          <li key={s.section_id} className="rounded-xl border border-line-soft bg-card-2 p-3">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <p className="text-sm font-semibold text-ink">{s.section_path || "(mục không có tiêu đề)"}</p>
              <span className="text-xs text-muted">
                #{s.section_id} · {s.chunk_count} đoạn
              </span>
            </div>
            <p className="mt-1.5 max-h-56 overflow-auto whitespace-pre-wrap break-words text-xs leading-5 text-ink">
              {/* R-14: URL in trong văn bản cũng phải bấm được ở màn quản trị. */}
              <Linkify text={s.text || "(mục này không có chữ)"} />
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
            aria-label="Xem các mục trước"
          >
            <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Trước
          </Button>
          <Button
            variant="ghost"
            className="px-3 py-1.5 text-xs"
            disabled={to >= total}
            onClick={() => setOffset(offset + PAGE_SIZE)}
            aria-label="Xem các mục sau"
          >
            Sau
            <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
          </Button>
        </div>
      )}
    </div>
  );
}
