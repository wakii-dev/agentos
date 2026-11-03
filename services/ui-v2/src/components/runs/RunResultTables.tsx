/**
 * Thẻ "Kết quả" (spec ams-inc-08-1-aegis T-15 / OQ-11) — CHUNG cho mọi quy trình: định nghĩa
 * quy trình khai `result_steps`, `GET /runs/{id}/summary` trả `results` = bảng output của chính
 * các bước đó; thẻ vẽ mỗi bảng thành một bảng đọc được. Không có `results` ⇒ không vẽ gì.
 *
 * Luật hiển thị (server gửi giá trị THÔ, FE chỉ định dạng — không bịa, không làm tròn thêm):
 * số theo ngôn ngữ đang chọn (`fmtNumber`, có dấu phân cách hàng nghìn), ô vắng/rỗng = "chưa có",
 * đúng/sai = "Có"/"Không", danh sách/đối tượng = JSON gọn. Tên cột = tên cột của bảng (dữ liệu).
 */
import { Card } from "@/components/ui";
import { fmtNumber } from "@/lib/format";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";
import type { RunSummaryResultTable } from "@/lib/teachRunResultApi";
import { useRunSummary } from "@/components/runs/useRunSummary";

const MSG = defineMessages({
  title: { id: "work.runs.result-tables.title", defaultMessage: "Kết quả", description: "Tiêu đề thẻ các bảng kết quả của ca làm (bước quy trình khai là kết quả)" },
  missing: { id: "work.runs.result-tables.missing", defaultMessage: "chưa có", description: "Ô bảng kết quả không có giá trị (rỗng / null)" },
  yes: { id: "work.runs.result-tables.yes", defaultMessage: "Có", description: "Ô bảng kết quả có giá trị đúng (true)" },
  no: { id: "work.runs.result-tables.no", defaultMessage: "Không", description: "Ô bảng kết quả có giá trị sai (false)" },
  empty: { id: "work.runs.result-tables.empty", defaultMessage: "Bảng không có dòng nào.", description: "Bước đã chạy xong nhưng bảng kết quả không có dòng" },
  truncated: { id: "work.runs.result-tables.truncated", defaultMessage: "Chỉ hiện {shown} dòng đầu trên tổng {total} dòng.", description: "Bảng kết quả bị cắt; {shown} = số dòng hiện, {total} = tổng số dòng (đã định dạng số)" },
  skipped: { id: "work.runs.result-tables.skipped", defaultMessage: "Bước này được bỏ qua trong lượt chạy này.", description: "Bước kết quả bị bỏ qua (điều kiện không thoả)" },
  failed: { id: "work.runs.result-tables.failed", defaultMessage: "Bước này bị lỗi nên không có bảng kết quả.", description: "Bước kết quả bị lỗi" },
  notRun: { id: "work.runs.result-tables.not-run", defaultMessage: "Bước này chưa chạy trong lượt chạy này.", description: "Bước kết quả không có trong lượt chạy" },
  noTable: { id: "work.runs.result-tables.no-table", defaultMessage: "Bước này không trả về bảng.", description: "Bước kết quả chạy xong nhưng không có output dạng bảng" },
  unreadable: { id: "work.runs.result-tables.unreadable", defaultMessage: "Không đọc lại được bảng của bước này — thử tải lại trang.", description: "Bảng kết quả lưu ngoài (file lớn) không đọc lại được" },
  notDone: { id: "work.runs.result-tables.not-done", defaultMessage: "Bước này chưa có kết quả.", description: "Bước kết quả ở trạng thái khác (đang chờ, đang chạy…)" },
});

const STATUS_NOTE: Record<string, MessageDescriptor> = {
  skipped: MSG.skipped, failed: MSG.failed, not_run: MSG.notRun,
  no_table: MSG.noTable, unreadable: MSG.unreadable,
};

/** Một ô bảng kết quả → chữ hiển thị (thuần, có test). */
export function formatResultCell(value: unknown): string {
  if (value === null || value === undefined || value === "") return t(MSG.missing);
  if (typeof value === "boolean") return value ? t(MSG.yes) : t(MSG.no);
  // Đủ chữ số thập phân của giá trị gốc — FE không làm tròn (mặc định Intl cắt ở 3 chữ số).
  if (typeof value === "number") return fmtNumber(value, { maximumFractionDigits: 20 });
  if (typeof value === "string") return value;
  return JSON.stringify(value);
}

function ResultTable({ table, index }: { table: RunSummaryResultTable; index: number }) {
  const headingId = `run-result-table-${index}`;
  const note = table.status === "succeeded" ? null : (STATUS_NOTE[table.status] ?? MSG.notDone);
  return (
    <section className="flex flex-col gap-2">
      <h3 id={headingId} className="text-sm font-semibold text-ink" data-i18n="user-content">{table.title}</h3>
      {note ? (
        <p className="text-sm text-muted">{t(note)}</p>
      ) : table.rows.length === 0 ? (
        <p className="text-sm text-muted">{t(MSG.empty)}</p>
      ) : (
        <div className="scrollbar-ui max-h-[60vh] overflow-auto rounded-xl border border-line"
          role="region" aria-labelledby={headingId} tabIndex={0}>
          <table className="w-full border-collapse text-xs" data-i18n="user-content">
            <thead className="sticky top-0 bg-card-2">
              <tr>
                {table.columns.map((column) => (
                  <th key={column} scope="col"
                    className="whitespace-nowrap border-b border-line px-2 py-1.5 text-left font-semibold text-ink">
                    {column}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {table.rows.map((row, r) => (
                <tr key={r} className="border-b border-line last:border-0">
                  {table.columns.map((column, c) => (
                    <td key={column}
                      className={typeof row[c] === "number" ? "whitespace-nowrap px-2 py-1 text-right tabular-nums text-ink" : "px-2 py-1 text-ink"}>
                      {formatResultCell(row[c])}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {!note && table.truncated && (
        <p className="text-xs text-status-warn">
          {t(MSG.truncated, { shown: fmtNumber(table.rows.length), total: fmtNumber(table.row_count) })}
        </p>
      )}
    </section>
  );
}

export function RunResultTables({ runId, ready }: { runId: string; ready: boolean }) {
  const q = useRunSummary(runId, ready);
  const results = q.data?.results ?? [];
  if (results.length === 0) return null;
  return (
    <Card className="mb-4">
      <h2 className="mb-3 font-semibold text-ink">{t(MSG.title)}</h2>
      <div className="flex flex-col gap-5">
        {results.map((table, i) => <ResultTable key={table.step_id} table={table} index={i} />)}
      </div>
    </Card>
  );
}
