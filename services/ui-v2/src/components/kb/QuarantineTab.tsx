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
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  filtered: { id: "kb.quarantine-tab.filtered", defaultMessage: "Đang xem bảng bị giữ của văn bản {doc}", description: "Đang lọc theo văn bản" },
  clear: { id: "kb.quarantine-tab.clear", defaultMessage: "Bỏ lọc", description: "Nút" },
  loading: { id: "kb.quarantine-tab.loading", defaultMessage: "Đang tải danh sách bảng bị giữ…", description: "Spinner" },
  loadError: { id: "kb.quarantine-tab.load-error", defaultMessage: "Không tải được danh sách bảng bị giữ — có thể bạn thiếu quyền kb.admin.", description: "Lỗi" },
  emptyTitle: { id: "kb.quarantine-tab.empty-title", defaultMessage: "Không có bảng nào đang bị giữ", description: "Rỗng" },
  emptyHint: { id: "kb.quarantine-tab.empty-hint", defaultMessage: "Khi cổng nạp phát hiện một bảng trùng lần nạp trước, lẫn ký tự nhiễu, có ô không khớp văn bản nguồn hoặc giá trị không phải số, bảng đó được giữ ở đây chờ người xử lý thay vì dùng để trả lời.", description: "Rỗng" },
  intro: { id: "kb.quarantine-tab.intro", defaultMessage: "Các bảng cổng nạp giữ lại để người phụ trách xem: sửa văn bản nguồn rồi nạp lại, hoặc bỏ nếu không dùng. Bảng ở đây KHÔNG được dùng để trả lời.", description: "Giải thích" },
  caption: { id: "kb.quarantine-tab.caption", defaultMessage: "Bảng đang bị giữ ở hàng chờ quarantine", description: "Caption" },
  colTable: { id: "kb.quarantine-tab.col-table", defaultMessage: "Bảng", description: "Tiêu đề cột" },
  colDoc: { id: "kb.quarantine-tab.col-doc", defaultMessage: "Văn bản", description: "Tiêu đề cột" },
  colReason: { id: "kb.quarantine-tab.col-reason", defaultMessage: "Lý do giữ", description: "Tiêu đề cột" },
  colMeasure: { id: "kb.quarantine-tab.col-measure", defaultMessage: "Đại lượng", description: "Tiêu đề cột" },
  colRows: { id: "kb.quarantine-tab.col-rows", defaultMessage: "Số dòng", description: "Tiêu đề cột" },
  colUnit: { id: "kb.quarantine-tab.col-unit", defaultMessage: "Đơn vị tính", description: "Tiêu đề cột" },
  colAt: { id: "kb.quarantine-tab.col-at", defaultMessage: "Thời điểm", description: "Tiêu đề cột" },
  dept: { id: "kb.quarantine-tab.dept", defaultMessage: "Phòng ban: {d}", description: "Phòng ban" },
  loadingMore: { id: "kb.quarantine-tab.loading-more", defaultMessage: "Đang tải…", description: "Đang tải" },
  more: { id: "kb.quarantine-tab.more", defaultMessage: "Xem thêm", description: "Nút" },
});

/** Dải "đang lọc theo văn bản" + nút bỏ lọc (giữ nguyên tab, chỉ bỏ `document_id`). */
function DocumentFilterBar({ documentId, label, onClear }: {
  documentId: number; label: string; onClear: () => void;
}) {
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-xl bg-card-2 px-3 py-2 text-sm" role="status">
      <span className="text-ink">{t(MSG.filtered, { doc: label || `#${documentId}` })}</span>
      <Button variant="ghost" className="px-2 py-1 text-xs" onClick={onClear}>{t(MSG.clear)}</Button>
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

  if (q.isLoading) return <Spinner label={t(MSG.loading)} />;
  if (q.isError) {
    return (
      <ErrorNote message={t(MSG.loadError)} />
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
          title={t(MSG.emptyTitle)}
          hint={t(MSG.emptyHint)}
        />
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      {filterBar}
      <p className="text-sm text-muted">
        {t(MSG.intro)}
      </p>

      <div className="scrollbar-ui overflow-x-auto rounded-2xl border border-line">
        <table className="w-full min-w-[64rem] text-left text-sm">
          <caption className="sr-only">{t(MSG.caption)}</caption>
          <thead className="bg-card-2 text-xs uppercase text-muted">
            <tr>
              <th scope="col" className="px-4 py-3">{t(MSG.colTable)}</th>
              <th scope="col" className="px-4 py-3">{t(MSG.colDoc)}</th>
              <th scope="col" className="px-4 py-3">{t(MSG.colReason)}</th>
              <th scope="col" className="px-4 py-3">{t(MSG.colMeasure)}</th>
              <th scope="col" className="px-4 py-3">{t(MSG.colRows)}</th>
              <th scope="col" className="px-4 py-3">{t(MSG.colUnit)}</th>
              <th scope="col" className="px-4 py-3">{t(MSG.colAt)}</th>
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
                  {row.document_title && <p className="text-muted" data-i18n="user-content">{row.document_title}</p>}
                  <p className="text-muted">{t(MSG.dept, { d: departmentLabel(row.department_slug) })}</p>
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
            {q.isFetchingNextPage ? t(MSG.loadingMore) : t(MSG.more)}
          </Button>
        </div>
      )}
    </div>
  );
}
