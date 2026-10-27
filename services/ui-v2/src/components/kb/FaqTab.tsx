/**
 * Tab "FAQ" — danh sách PHẲNG để rà / duyệt FAQ theo bộ lọc (spec R-24, R-28 + wave-4
 * R-25 + kb-doc-faq-lifecycle R-2, R-20). Cây Văn bản → FAQ ở tab "Văn bản"; hai màn
 * dùng CHUNG mảnh hiển thị (`DocTreeFaqBits`), nút (`FaqRowActions`) và hộp thoại.
 *
 * **Nút của một hàng đến TỪ SERVER** (`allowed_actions`): màn render đúng tập đó, không
 * suy quyền từ `status`. Không còn nút xoá (R-2) hay "Yêu cầu chỉnh sửa" (R-3).
 */
import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { faqErrorMessage, faqSectionLabel, kbFaqApi, type KbFaqFilters } from "@/lib/kbFaqApi";
import { kbApi } from "@/lib/kbApi";
import type { KbFaq } from "@/lib/kbFaqTypes";
import { faqCodeOf } from "@/lib/kbFaqLabels";
import { fmtDateTime } from "@/lib/format";
import { Button, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { Linkify } from "@/components/kb/Linkify";
import { FaqEditDialog } from "@/components/kb/FaqEditDialog";
import { FaqApprovalBar } from "@/components/kb/FaqApprovalBar";
import { FaqFilters } from "@/components/kb/FaqFilters";
import { FaqRowActions } from "@/components/kb/FaqRowActions";
import { FaqHistoryDialog } from "@/components/kb/FaqHistoryDialog";
import { FaqRowFlags, FaqRowOutcome, FaqStateBadge } from "@/components/kb/DocTreeFaqBits";

/** Từ vựng dự phòng khi backend chưa gửi `statuses` (bản trước R-6). */
const FALLBACK_STATUSES = [
  "candidate", "published", "rejected", "changes_requested", "retracted", "archived",
];

/**
 * Trạng thái mà một FAQ ĐỊNH phục vụ, nên thiếu embedding là điều đáng báo "chưa
 * nhúng". Chỉ là GỢI Ý HIỂN THỊ (không phải suy quyền — quyền ở `allowed_actions`):
 * tách thành hằng tập để tránh so sánh trạng thái bằng literal rải trong JSX.
 */
const SERVING_STATUSES = ["published"];

export function FaqTab() {
  const [filters, setFilters] = useState<KbFaqFilters>({});
  /** `null` = thêm mới; một id = sửa (kèm `allowed_actions` của hàng nếu có). */
  const [editing, setEditing] = useState<{ id: number | null; row?: KbFaq } | undefined>(undefined);
  const [history, setHistory] = useState<{ id: number; code: string } | null>(null);

  const list = useQuery({
    queryKey: ["kb", "faq", "list", filters],
    queryFn: () => kbFaqApi.listFaq(filters),
  });
  const categories = useQuery({
    queryKey: ["kb", "categories"],
    queryFn: () => kbApi.listCategories(),
  });

  const rows = useMemo(() => list.data?.faq ?? [], [list.data]);
  const needsReview = rows.filter((r) => r.needs_review).length;
  const statuses = list.data?.statuses ?? FALLBACK_STATUSES;
  const edit = (id: number, row?: KbFaq) => setEditing({ id, row: row ?? rows.find((r) => r.id === id) });

  return (
    <div className="flex flex-col gap-4">
      {/* R-19 — hàng chờ phê duyệt theo từng bước; tự ẩn khi tenant chưa có chuỗi.
          Dùng lại ĐÚNG form sửa của tab này. */}
      <FaqApprovalBar onEdit={edit} />

      <FaqFilters
        value={filters}
        onChange={setFilters}
        statuses={statuses}
        categories={(categories.data?.categories ?? []).filter((c) => c.status === "active")}
      />

      <div className="flex">
        <Button className="ml-auto" onClick={() => setEditing({ id: null })}>
          <Plus className="h-4 w-4" aria-hidden="true" /> Thêm FAQ
        </Button>
      </div>

      {needsReview > 0 && (
        <ErrorNote
          message={`${needsReview} FAQ sửa tay đang chờ xem lại vì mục văn bản nguồn đã thay đổi — các FAQ này tạm không được dùng để trả lời nhanh.`}
        />
      )}

      {editing !== undefined && (
        <FaqEditDialog faqId={editing.id} allowedActions={editing.row?.allowed_actions}
          onClose={() => setEditing(undefined)} />
      )}
      {history && (
        <FaqHistoryDialog faqId={history.id} code={history.code} onClose={() => setHistory(null)} />
      )}

      {list.isLoading && <Spinner label="Đang tải FAQ…" />}
      {list.isError && (
        <ErrorNote message={faqErrorMessage(list.error, "Không tải được danh sách FAQ — có thể bạn thiếu quyền kb.admin.")} />
      )}

      {!list.isLoading && !list.isError && rows.length === 0 && (
        <EmptyState
          title="Không có FAQ nào khớp"
          hint="FAQ được sinh tự động sau khi nạp văn bản và chỉ xuất bản khi qua đủ 5 điều kiện của cổng. Bạn cũng có thể thêm thủ công."
        />
      )}

      {rows.length > 0 && (
        <div className="overflow-x-auto rounded-2xl border border-line" data-testid="faq-table">
          <table className="w-full min-w-[60rem] text-left text-sm">
            <caption className="sr-only">Danh sách FAQ của kho văn bản</caption>
            <thead className="bg-card-2 text-xs uppercase text-muted">
              <tr>
                <th scope="col" className="px-4 py-3">Câu hỏi / đáp án</th>
                <th scope="col" className="px-4 py-3">Nguồn</th>
                <th scope="col" className="px-4 py-3">Trạng thái</th>
                <th scope="col" className="px-4 py-3">Cập nhật</th>
                <th scope="col" className="px-4 py-3">Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => {
                const code = faqCodeOf(row);
                return (
                  <tr key={row.id} className="border-t border-line-soft align-top"
                    data-testid={`faq-row-${row.id}`}>
                    <td className="px-4 py-3">
                      <button type="button" onClick={() => setHistory({ id: row.id, code })}
                        className="text-left font-medium text-ink hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                        aria-label={`Xem chi tiết và lịch sử ${code}`} data-testid={`faq-history-${row.id}`}>
                        {row.question}
                      </button>
                      <p className="font-mono text-xs text-muted">{code}</p>
                      <p className="mt-1 line-clamp-2 text-xs text-muted">
                        {/* R-14: URL trong đáp án FAQ phải bấm được. */}
                        <Linkify text={row.answer} />
                      </p>
                      <FaqRowOutcome row={row} />
                      {row.reject_reason && !row.cancel_reason_code && (
                        <p className="mt-1 text-xs text-status-err">{row.reject_reason}</p>
                      )}
                    </td>
                    <td className="px-4 py-3 text-xs text-muted">
                      <p>{row.doc_code || row.document_title || "—"}</p>
                      <p>{faqSectionLabel(row.section_label, row.section_path) || "—"}</p>
                      {row.category_label && <p className="mt-1 text-ink">{row.category_label}</p>}
                    </td>
                    <td className="px-4 py-3" data-testid={`faq-status-${row.id}`}>
                      <FaqStateBadge row={row} />
                      <div className="mt-1"><FaqRowFlags row={row} /></div>
                      {!row.has_embedding && SERVING_STATUSES.includes(row.status) && (
                        <p className="text-xs text-muted">chưa nhúng</p>
                      )}
                      {row.unhelpful_total > 0 && (
                        <p className="text-xs text-status-warn">{row.unhelpful_total} 👎</p>
                      )}
                    </td>
                    <td className="px-4 py-3 text-xs text-muted">{fmtDateTime(row.updated_at)}</td>
                    <td className="px-4 py-3">
                      <FaqRowActions row={row} code={code} onEdit={edit} />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
