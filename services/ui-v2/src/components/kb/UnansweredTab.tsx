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
 *
 * Câu hỏi đã được redact PII trước khi lưu (R-08) nên hiện được trên màn quản trị.
 * Từ vựng lý do lấy từ `reasons` của chính phản hồi — `kb_unanswered.reason` không
 * có CHECK và mã rải trong các tầng cascade, một bản copy ở FE sẽ lệch.
 */
import { useId, useState } from "react";
import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { Download, Plus } from "lucide-react";
import { kbApi } from "@/lib/kbApi";
import { faqErrorMessage, kbFaqApi, saveExportFile } from "@/lib/kbFaqApi";
import type { KbExportFormat, KbUnansweredFilters, KbUnansweredRow } from "@/lib/kbFaqTypes";
import { fmtDateTime } from "@/lib/format";
import { unansweredReasonLabel } from "@/lib/kbLabels";
import { Button, EmptyState, ErrorNote, Spinner, TextInput } from "@/components/ui";
import { FaqEditDialog } from "@/components/kb/FaqEditDialog";

const SELECT_CLS =
  "rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink transition " +
  "focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent";

/** Bộ lọc backlog — presentational, không tự gọi API (một chỗ quyết định query). */
function BacklogFilters({ value, onChange, reasons, categories }: {
  value: KbUnansweredFilters;
  onChange: (next: KbUnansweredFilters) => void;
  /** Từ vựng lý do do backend gửi kèm dữ liệu. */
  reasons: string[];
  categories: { id: number; label: string }[];
}) {
  const ids = useId();
  return (
    <div className="flex flex-wrap items-end gap-3">
      <div className="flex flex-col gap-1">
        <label htmlFor={`${ids}-from`} className="text-xs font-medium text-ink">Từ ngày</label>
        <TextInput
          id={`${ids}-from`} type="date" value={value.date_from ?? ""}
          onChange={(e) => onChange({ ...value, date_from: e.target.value || undefined })}
        />
      </div>
      <div className="flex flex-col gap-1">
        <label htmlFor={`${ids}-to`} className="text-xs font-medium text-ink">Đến ngày</label>
        <TextInput
          id={`${ids}-to`} type="date" value={value.date_to ?? ""}
          onChange={(e) => onChange({ ...value, date_to: e.target.value || undefined })}
        />
      </div>
      <div className="flex flex-col gap-1">
        <label htmlFor={`${ids}-reason`} className="text-xs font-medium text-ink">Lý do</label>
        <select
          id={`${ids}-reason`} className={SELECT_CLS} value={value.reason ?? ""}
          onChange={(e) => onChange({ ...value, reason: e.target.value || undefined })}
        >
          <option value="">Mọi lý do</option>
          {reasons.map((r) => <option key={r} value={r}>{unansweredReasonLabel(r)}</option>)}
        </select>
      </div>
      <div className="flex flex-col gap-1">
        <label htmlFor={`${ids}-category`} className="text-xs font-medium text-ink">Danh mục</label>
        <select
          id={`${ids}-category`} className={SELECT_CLS} value={value.category_id ?? ""}
          onChange={(e) =>
            onChange({ ...value, category_id: e.target.value ? Number(e.target.value) : undefined })}
        >
          <option value="">Mọi danh mục</option>
          {categories.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
        </select>
      </div>
      <label className="flex items-center gap-2 text-sm text-ink">
        <input
          type="checkbox" className="h-4 w-4 accent-accent"
          checked={!!value.include_resolved}
          onChange={(e) => onChange({ ...value, include_resolved: e.target.checked || undefined })}
        />
        Kể cả câu đã xử lý
      </label>
    </div>
  );
}

/** Nút xuất Excel/CSV. Lỗi quá trần (422) hiện NGUYÊN VĂN `message_vi`. */
function ExportButtons({ filters }: { filters: KbUnansweredFilters }) {
  const [error, setError] = useState("");
  const run = useMutation({
    mutationFn: async (format: KbExportFormat) =>
      saveExportFile(await kbFaqApi.exportUnanswered(filters, format)),
    onMutate: () => setError(""),
    onError: (err) => setError(faqErrorMessage(err, "Không xuất được danh sách.")),
  });

  return (
    <div className="flex flex-col items-end gap-1">
      <div className="flex gap-2">
        <Button variant="ghost" disabled={run.isPending} onClick={() => run.mutate("xlsx")}>
          <Download className="h-4 w-4" aria-hidden="true" /> Xuất Excel
        </Button>
        <Button variant="ghost" disabled={run.isPending} onClick={() => run.mutate("csv")}>
          <Download className="h-4 w-4" aria-hidden="true" /> Xuất CSV
        </Button>
      </div>
      {error && <ErrorNote message={error} />}
    </div>
  );
}

export function UnansweredTab() {
  const [filters, setFilters] = useState<KbUnansweredFilters>({});
  /** Dòng backlog đang được chuyển thành FAQ (`null` = không mở form). */
  const [creating, setCreating] = useState<KbUnansweredRow | null>(null);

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
                  <td className="px-4 py-3 text-xs text-muted">{row.category_label || "—"}</td>
                  <td className="px-4 py-3 text-xs text-muted">
                    {row.stopped_at_tier || "—"}
                    {row.top_score != null && ` · điểm ${row.top_score.toFixed(2)}`}
                  </td>
                  <td className="px-4 py-3 text-xs text-muted">{fmtDateTime(row.created_at)}</td>
                  <td className="px-4 py-3">
                    {row.resolved_at ? (
                      <span className="text-xs text-status-ok">Đã xử lý</span>
                    ) : (
                      <Button
                        variant="ghost" className="px-2 py-1 text-xs"
                        onClick={() => setCreating(row)}
                        aria-label={`Tạo câu hỏi đáp cho câu chưa trả lời #${row.id}`}
                      >
                        <Plus className="h-3 w-3" aria-hidden="true" /> Tạo câu hỏi đáp
                      </Button>
                    )}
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
