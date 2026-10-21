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
 */
import { useInfiniteQuery } from "@tanstack/react-query";
import { kbWorklistApi, quarantineReasonLabel } from "@/lib/kbWorklistApi";
import type { KbQuarantinedTable } from "@/lib/kbWorklistApi";
import { fmtDateTime } from "@/lib/format";
import { Badge, Button, EmptyState, ErrorNote, Spinner } from "@/components/ui";

export function QuarantineTab() {
  const q = useInfiniteQuery({
    queryKey: ["kb", "quarantine"],
    queryFn: ({ pageParam }) => kbWorklistApi.quarantine({ cursor: pageParam }),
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

  if (rows.length === 0) {
    return (
      <EmptyState
        title="Không có bảng nào đang bị giữ"
        hint="Khi cổng nạp phát hiện một bảng trùng lần nạp trước, lẫn ký tự nhiễu, có ô không khớp văn bản nguồn hoặc giá trị không phải số, bảng đó được giữ ở đây chờ người xử lý thay vì dùng để trả lời."
      />
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-muted">
        Các bảng cổng nạp giữ lại để người phụ trách xem: sửa văn bản nguồn rồi nạp
        lại, hoặc bỏ nếu không dùng. Bảng ở đây KHÔNG được dùng để trả lời.
      </p>

      <div className="overflow-x-auto rounded-2xl border border-line">
        <table className="w-full min-w-[56rem] text-left text-sm">
          <caption className="sr-only">Bảng đang bị giữ ở hàng chờ quarantine</caption>
          <thead className="bg-card-2 text-xs uppercase text-muted">
            <tr>
              <th scope="col" className="px-4 py-3">Bảng</th>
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
