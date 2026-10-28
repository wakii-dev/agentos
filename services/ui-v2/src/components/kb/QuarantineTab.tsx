/**
 * Tab "Quarantine" (Bảng bị giữ) — hàng chờ các bảng mà cổng ingest xác định
 * (`table_verify`) tạm giữ ngoài phần trả lời (spec kb-harness-wave-4 **R-27** (b)
 * + **R-22** · T-16 · AD-2 · AD-4).
 *
 * Đây là một TAB của trang Quản trị kho văn bản, KHÔNG phải mục nav mới (AD-4):
 * cùng một việc "trông kho tri thức", cùng quyền `kb.admin`. Dữ liệu qua typed
 * client (`kbWorklistApi`), phân trang bằng con trỏ (api-contract.md §3) — bấm
 * "Xem thêm" nối trang kế, không có `?page=`/`?offset=`.
 *
 * Màn chỉ ĐỌC: lý do giữ (vì sao cổng không nhận) là thông tin để người phụ trách
 * quyết "sửa văn bản nguồn hay bỏ" — thao tác sửa/bỏ nằm ở đường ingest, không
 * dựng cửa ghi thứ hai ở đây.
 *
 * v2 (R-29, R-37, R-52): server lọc theo phòng ban của người xem; mỗi dòng có link ngược
 * sang văn bản chứa bảng (tab Văn bản) + phòng ban; tab nhận `?document_id=` (link "Xử lý
 * một phần" của tab Văn bản, `kbQuarantineSearch`) để chỉ hiện bảng của một văn bản.
 */
import { useInfiniteQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { kbWorklistApi, quarantineReasonLabel } from "@/lib/kbWorklistApi";
import type { KbQuarantinedTable } from "@/lib/kbWorklistApi";
import { fmtDateTime } from "@/lib/format";
import { departmentLabel } from "@/lib/kbQualityLabels";
import { KB_QUARANTINE_DOC_PARAM, parseDocumentIdParam } from "@/lib/kbDocLabels";
import { Badge, Button, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { kbDocumentSearch } from "@/components/kb/DocLifecycleShared";

/** Dải "đang lọc theo văn bản" + nút bỏ lọc (giữ nguyên tab, chỉ bỏ `document_id`). */
function DocumentFilterBar({ documentId, label, onClear }: {
  documentId: number; label: string; onClear: () => void;
}) {
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-xl bg-card-2 px-3 py-2 text-sm" role="status">
      <span className="text-ink">Đang xem bảng bị giữ của văn bản {label || `#${documentId}`}</span>
      <Button variant="ghost" className="px-2 py-1 text-xs" onClick={onClear}>Bỏ lọc</Button>
    </div>
  );
}

export function QuarantineTab() {
  const [params, setParams] = useSearchParams();
  const documentId = parseDocumentIdParam(params.get(KB_QUARANTINE_DOC_PARAM));
  const clearDocument = () => {
    const next = new URLSearchParams(params);
    next.delete(KB_QUARANTINE_DOC_PARAM);
    setParams(next);
  };
  const q = useInfiniteQuery({
    queryKey: ["kb", "quarantine", documentId ?? null],
    queryFn: ({ pageParam }) => kbWorklistApi.quarantine({ cursor: pageParam, document_id: documentId }),
    initialPageParam: undefined as string | undefined,
    // `next_cursor` là `null` ở trang cuối ⇒ dừng; con trỏ mờ, FE không tự dựng.
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });

  if (q.isLoading) return <Spinner label="Đang tải danh sách bảng bị giữ…" />;
  if (q.isError) {
    return (
      <ErrorNote message="Không tải được danh sách bảng bị giữ — có thể bạn thiếu quyền kb.admin." />
    );
  }

  const rows: KbQuarantinedTable[] = (q.data?.pages ?? []).flatMap((p) => p.items);
  const filterBar = documentId !== undefined && (
    <DocumentFilterBar documentId={documentId} label={rows[0]?.document_display_code ?? ""} onClear={clearDocument} />
  );

  if (rows.length === 0) {
    return (
      <div className="flex flex-col gap-4">
        {filterBar}
        <EmptyState
          title="Không có bảng nào đang bị giữ"
          hint="Khi cổng nạp phát hiện một bảng trùng lần nạp trước, lẫn ký tự nhiễu, có ô không khớp văn bản nguồn hoặc giá trị không phải số, bảng đó được giữ ở đây chờ người xử lý thay vì dùng để trả lời."
        />
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      {filterBar}
      <p className="text-sm text-muted">
        Các bảng cổng nạp giữ lại để người phụ trách xem: sửa văn bản nguồn rồi nạp
        lại, hoặc bỏ nếu không dùng. Bảng ở đây KHÔNG được dùng để trả lời.
      </p>

      <div className="overflow-x-auto rounded-2xl border border-line">
        <table className="w-full min-w-[64rem] text-left text-sm">
          <caption className="sr-only">Bảng đang bị giữ ở hàng chờ quarantine</caption>
          <thead className="bg-card-2 text-xs uppercase text-muted">
            <tr>
              <th scope="col" className="px-4 py-3">Bảng</th>
              <th scope="col" className="px-4 py-3">Văn bản</th>
              <th scope="col" className="px-4 py-3">Lý do giữ</th>
              <th scope="col" className="px-4 py-3">Đại lượng</th>
              <th scope="col" className="px-4 py-3">Số dòng</th>
              <th scope="col" className="px-4 py-3">Đơn vị</th>
              <th scope="col" className="px-4 py-3">Thời điểm</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id} className="border-t border-line-soft align-top">
                <td className="px-4 py-3">
                  <p className="text-ink">{row.title || row.table_key}</p>
                  <p className="text-xs text-muted">{row.table_key}</p>
                </td>
                <td className="px-4 py-3 text-xs">
                  {row.document_id != null ? (
                    <Link to={{ search: kbDocumentSearch(row.document_id) }}
                      className="font-semibold text-accent underline-offset-2 hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
                      {row.document_display_code || `#${row.document_id}`}
                    </Link>
                  ) : <span className="text-muted">—</span>}
                  {row.document_title && <p className="text-muted">{row.document_title}</p>}
                  <p className="text-muted">Phòng ban: {departmentLabel(row.department_slug)}</p>
                </td>
                <td className="px-4 py-3">
                  <Badge className="bg-status-warn-bg text-status-warn">
                    {quarantineReasonLabel(row.quarantine_reason)}
                  </Badge>
                </td>
                <td className="px-4 py-3 text-xs text-muted">{row.measure || "—"}</td>
                <td className="px-4 py-3 text-xs text-muted">{row.row_count}</td>
                <td className="px-4 py-3 text-xs text-muted">{row.unit || "—"}</td>
                <td className="px-4 py-3 text-xs text-muted">{fmtDateTime(row.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {q.hasNextPage && (
        <div className="flex justify-center">
          <Button
            variant="ghost"
            disabled={q.isFetchingNextPage}
            onClick={() => q.fetchNextPage()}
          >
            {q.isFetchingNextPage ? "Đang tải…" : "Xem thêm"}
          </Button>
        </div>
      )}
    </div>
  );
}
