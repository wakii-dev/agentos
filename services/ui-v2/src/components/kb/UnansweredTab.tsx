/**
 * Tab "Câu chưa trả lời được" — backlog mọi lượt từ chối (R-07), nay là **danh
 * sách việc làm được** (spec kb-quality-wave-2 **R-26**, phiếu #20 · #24).
 *
 * Ba thứ R-26 thêm vào:
 *  1. **lọc** theo ngày / lý do / danh mục — backend lọc (`GET /kb/unanswered`),
 *     không lọc ở FE, nên `total` khớp đúng bộ lọc đang áp;
 *  2. **xuất Excel/CSV** để gửi người phụ trách bổ sung tài liệu — tệp là TOÀN BỘ
 *     tập khớp bộ lọc (không phải trang đang xem), quá trần thì backend trả 422 kèm
 *     câu tiếng Việt chứ không cắt bớt âm thầm;
 *  3. **"Tạo câu hỏi đáp"** — mở form thêm FAQ điền sẵn câu hỏi + `source_unanswered_id`.
 *     FAQ mới vào chuỗi duyệt R-19 như mọi FAQ khác; dòng backlog chỉ chuyển "đã xử
 *     lý" sau bước duyệt CUỐI, không phải lúc tạo.
 *  4. **v2 (R-37, R-52)** — server lọc theo phòng ban (Cấp 1 / Cấp 2: danh mục phòng mình +
 *     câu chưa phân loại, OQ-15; Quản trị: mọi phòng); dòng hiện phòng ban và "Đã tạo
 *     VB-…-Fnnn · trạng thái"; Quản trị chỉ xem thì không có nút tạo (D-15).
 *
 * Câu hỏi đã được redact PII trước khi lưu (R-08) nên hiện được trên màn quản trị.
 * Từ vựng lý do lấy từ `reasons` của chính phản hồi — `kb_unanswered.reason` không
 * có CHECK và mã rải trong các tầng cascade, một bản copy ở FE sẽ lệch.
 */
import { useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { kbApi } from "@/lib/kbApi";
import { faqErrorMessage, faqStatusLabel, kbFaqApi } from "@/lib/kbFaqApi";
import type { KbUnansweredFilters, KbUnansweredRow } from "@/lib/kbFaqTypes";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import { fmtDateTime } from "@/lib/format";
import { unansweredReasonLabel } from "@/lib/kbLabels";
import { departmentLabel, readScopeNote } from "@/lib/kbQualityLabels";
import { Button, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { FaqEditDialog } from "@/components/kb/FaqEditDialog";
import { FaqHistoryDialog } from "@/components/kb/FaqHistoryDialog";
import { useCanConfigure } from "@/components/kb/LifecycleConfigShared";
import { BacklogFilters, ExportButtons } from "@/components/kb/UnansweredFilters";

/**
 * Ô thao tác của một dòng (v2 R-52): FAQ đã tạo từ câu này ⇒ "Đã tạo VB-…-Fnnn · trạng
 * thái" (bấm mở FAQ; đã xử lý ⇒ "✓ Đã xử lý"); chưa có ⇒ nút tạo — trừ Quản trị chỉ xem
 * (`admin_read_only`, D-15: không thêm FAQ thay Cấp 1 / Cấp 2) thì "—".
 */
function RowAction({ row, canCreate, onCreate, onOpenFaq }: {
  row: KbUnansweredRow; canCreate: boolean;
  onCreate: () => void; onOpenFaq: (id: number, code: string) => void;
}) {
  if (row.created_faq_id != null) {
    const code = row.created_faq_code || `#${row.created_faq_id}`;
    const faqId = row.created_faq_id;
    return (
      <p className="text-xs text-muted">
        {row.resolved_at ? <span className="text-status-ok">✓ Đã xử lý</span> : "Đã tạo"}{" "}
        <button type="button" onClick={() => onOpenFaq(faqId, code)} aria-label={`Mở FAQ ${code}`}
          className="font-semibold text-accent underline-offset-2 hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
          {code}
        </button>
        {row.created_faq_status && ` · ${faqStatusLabel(row.created_faq_status)}`}
      </p>
    );
  }
  if (row.resolved_at) return <span className="text-xs text-status-ok">Đã xử lý</span>;
  if (!canCreate) return <span className="text-xs text-muted">—</span>;
  return (
    <Button variant="ghost" className="px-2 py-1 text-xs" onClick={onCreate}
      aria-label={`Tạo câu hỏi đáp cho câu chưa trả lời #${row.id}`}>
      <Plus className="h-3 w-3" aria-hidden="true" /> Tạo câu hỏi đáp
    </Button>
  );
}

export function UnansweredTab() {
  const [filters, setFilters] = useState<KbUnansweredFilters>({});
  /** Dòng backlog đang được chuyển thành FAQ (`null` = không mở form). */
  const [creating, setCreating] = useState<KbUnansweredRow | null>(null);
  const [faq, setFaq] = useState<{ id: number; code: string } | null>(null);
  const isAdmin = useCanConfigure();
  // D-15: Quản trị không là thành viên phòng ban ⇒ chỉ xem (không có nút tạo).
  const me = useQuery({
    queryKey: ["kb", "me", "permissions"], queryFn: () => kbLifecycleApi.myPermissions(), staleTime: 5 * 60_000,
  });
  const canCreate = !me.data?.admin_read_only;

  const backlog = useQuery({
    queryKey: ["kb", "unanswered", filters],
    queryFn: () => kbFaqApi.listUnanswered(filters),
    // Giữ trang trước trong lúc đổi bộ lọc: `reasons` (từ vựng của chính ô lọc) đi
    // kèm dữ liệu, nên nếu để `data` về `undefined` thì ô lọc lý do RỖNG đúng lúc
    // người dùng đang lọc — và lựa chọn đang chọn bị mất.
    placeholderData: keepPreviousData,
  });
  const categories = useQuery({
    queryKey: ["kb", "categories"], queryFn: () => kbApi.listCategories(),
  });

  const rows = backlog.data?.unanswered ?? [];
  const total = backlog.data?.total ?? 0;

  return (
    <div className="flex flex-col gap-4">
      <BacklogFilters
        value={filters} onChange={setFilters}
        reasons={backlog.data?.reasons ?? []}
        categories={(categories.data?.categories ?? []).filter((c) => c.status === "active")}
      />

      <div className="flex flex-wrap items-center gap-3">
        <p className="text-sm text-muted">
          {total} câu khớp bộ lọc
          {rows.length < total && ` · đang xem ${rows.length} câu mới nhất`}
          {` · ${readScopeNote(isAdmin)}`}
        </p>
        <div className="ml-auto"><ExportButtons filters={filters} /></div>
      </div>

      {creating && (
        <FaqEditDialog
          faqId={null}
          defaultQuestion={creating.question_redacted}
          sourceUnansweredId={creating.id}
          onClose={() => setCreating(null)}
        />
      )}

      {faq && <FaqHistoryDialog faqId={faq.id} code={faq.code} onClose={() => setFaq(null)} />}

      {backlog.isLoading && <Spinner label="Đang tải backlog…" />}
      {backlog.isError && (
        <ErrorNote
          message={faqErrorMessage(
            backlog.error,
            "Không tải được backlog — có thể bạn thiếu quyền kb.admin.",
          )}
        />
      )}

      {!backlog.isLoading && !backlog.isError && rows.length === 0 && (
        <EmptyState
          title="Không có câu hỏi nào khớp bộ lọc"
          hint="Mỗi lần Tím không đủ căn cứ để trả lời, câu hỏi sẽ xuất hiện ở đây."
        />
      )}

      {rows.length > 0 && (
        <div className="overflow-x-auto rounded-2xl border border-line">
          <table className="w-full min-w-[56rem] text-left text-sm">
            <caption className="sr-only">Câu hỏi chưa trả lời được</caption>
            <thead className="bg-card-2 text-xs uppercase text-muted">
              <tr>
                <th scope="col" className="px-4 py-3">Câu hỏi (đã che dữ liệu cá nhân)</th>
                <th scope="col" className="px-4 py-3">Lý do</th>
                <th scope="col" className="px-4 py-3">Danh mục</th>
                <th scope="col" className="px-4 py-3">Dừng ở tầng</th>
                <th scope="col" className="px-4 py-3">Thời điểm</th>
                <th scope="col" className="px-4 py-3">Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id} className="border-t border-line-soft align-top">
                  <td className="px-4 py-3 text-ink">{row.question_redacted}</td>
                  <td className="px-4 py-3 text-xs text-muted">{unansweredReasonLabel(row.reason)}</td>
                  {/* Nhãn danh mục do API trả — không tra lại từ GET /kb/categories. */}
                  <td className="px-4 py-3 text-xs text-muted">
                    <p>{row.category_label || "—"}</p>
                    <p>Phòng ban: {departmentLabel(row.department_slug)}</p>
                  </td>
                  <td className="px-4 py-3 text-xs text-muted">
                    {row.stopped_at_tier || "—"}
                    {row.top_score != null && ` · điểm ${row.top_score.toFixed(2)}`}
                  </td>
                  <td className="px-4 py-3 text-xs text-muted">{fmtDateTime(row.created_at)}</td>
                  <td className="px-4 py-3">
                    <RowAction row={row} canCreate={canCreate} onCreate={() => setCreating(row)}
                      onOpenFaq={(id, code) => setFaq({ id, code })} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
