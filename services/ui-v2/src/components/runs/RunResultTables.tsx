/**
 * Thẻ "Kết quả" (spec ams-inc-08-1-aegis T-15 / OQ-11) — CHUNG cho mọi quy trình: định nghĩa
 * quy trình khai `result_steps`, `GET /runs/{id}/summary` trả `results` = bảng output của chính
 * các bước đó; thẻ vẽ mỗi bảng thành một bảng đọc được. Không có `results` ⇒ không vẽ gì.
 *
 * Luật hiển thị (server gửi giá trị THÔ, FE chỉ định dạng — không bịa, không làm tròn thêm):
 * số theo ngôn ngữ đang chọn (`fmtNumber`, có dấu phân cách hàng nghìn), ô vắng/rỗng = "chưa có",
 * đúng/sai = "Có"/"Không", danh sách/đối tượng = chữ đọc được (`formatResultCell`, #1826 — không bao
 * giờ JSON thô hay "[object Object]"). Tên cột = nhãn cột khai ở `result_steps`
 * (`column_labels`), không khai ⇒ tên cột gốc; ô có nhãn giá trị khai (`value_labels`) ⇒ hiện nhãn
 * (spec chat-run-result-tables §2/§5). Nhãn là DỮ LIỆU định nghĩa, không qua `t()`. Cột server
 * đánh `column_sources = "page"` có thêm nhãn "từ trang web" (`PageSourceTag`, spec
 * cowork-untrusted-page-content R-5); không có trường ⇒ vẽ như cũ.
 *
 * `ResultTable` dùng chung cho trang lượt chạy và tin chat (`ChatRunResults`): trong chat truyền
 * `maxRows` + `runId` ⇒ cắt hiển thị và link "Còn N dòng — xem chi tiết" tới `/runs/:id`.
 */
import { useId } from "react";
import { Link } from "react-router-dom";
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
  tooLarge: { id: "work.runs.result-tables.too-large", defaultMessage: "Bảng này lớn — xem ở trang lượt chạy.", description: "Bảng kết quả quá trần để gửi trong tin chat (status too_large_for_chat)" },
  moreRows: { id: "work.runs.chat-results.more-rows", defaultMessage: "Còn {count} dòng — xem chi tiết", description: "Link dưới bảng kết quả trong tin chat khi còn dòng chưa hiện; {count} = số dòng còn lại (đã định dạng số)" },
  moreItems: { id: "work.runs.result-tables.more-items", defaultMessage: "(+{count} mục)", description: "Ô bảng kết quả là danh sách dài, chỉ hiện vài mục đầu; {count} = số mục còn lại (đã định dạng số)" },
  pageSource: { id: "work.runs.result-tables.page-source", defaultMessage: "từ trang web", description: "Nhãn nhỏ cạnh tên cột của bảng kết quả: giá trị cột đọc từ một trang web trên máy người dùng (server đặt column_sources = page), không phải dữ liệu nội bộ" },
  notDone: { id: "work.runs.result-tables.not-done", defaultMessage: "Bước này chưa có kết quả.", description: "Bước kết quả ở trạng thái khác (đang chờ, đang chạy…)" },
});

const STATUS_NOTE: Record<string, MessageDescriptor> = {
  skipped: MSG.skipped, failed: MSG.failed, not_run: MSG.notRun,
  no_table: MSG.noTable, unreadable: MSG.unreadable, too_large_for_chat: MSG.tooLarge,
};

/** Trạng thái bảng quá trần trong tin chat — mirror `chat_card_run_result.TOO_LARGE`. */
export const TOO_LARGE_FOR_CHAT = "too_large_for_chat";

/**
 * Trần hiển thị của ô có cấu trúc (#1826): tối đa ngần này mục mỗi danh sách (dư ⇒ "(+N mục)"),
 * lồng sâu hơn ngần này tầng ⇒ "…". Mirror Cowork `RunResultTablesView` (cùng luật, cùng số).
 */
export const RESULT_CELL_MAX_ITEMS = 10;
export const RESULT_CELL_MAX_DEPTH = 3;

/** Ô là danh sách / đối tượng (không phải giá trị đơn). */
export function isStructured(value: unknown): value is object {
  return value !== null && typeof value === "object";
}

function scalarText(value: unknown): string {
  if (value === null || value === undefined || value === "") return t(MSG.missing);
  if (typeof value === "boolean") return value ? t(MSG.yes) : t(MSG.no);
  // Đủ chữ số thập phân của giá trị gốc — FE không làm tròn (mặc định Intl cắt ở 3 chữ số).
  if (typeof value === "number") return fmtNumber(value, { maximumFractionDigits: 20 });
  return String(value);
}

/** Giá trị có nghĩa để hiện: bỏ ô vắng/rỗng và danh sách/đối tượng rỗng bên trong cấu trúc. */
function present(value: unknown): boolean {
  if (value === null || value === undefined || value === "") return false;
  if (Array.isArray(value)) return value.some(present);
  if (isStructured(value)) return Object.values(value).some(present);
  return true;
}

function capped(items: readonly unknown[]): { shown: unknown[]; more: string } {
  const kept = items.filter(present);
  const hidden = kept.length - RESULT_CELL_MAX_ITEMS;
  return {
    shown: kept.slice(0, RESULT_CELL_MAX_ITEMS),
    more: hidden > 0 ? t(MSG.moreItems, { count: fmtNumber(hidden) }) : "",
  };
}

const isScalarList = (value: unknown) => Array.isArray(value) && !value.some(isStructured);

/** Một giá trị trên MỘT dòng: đối tượng = các giá trị nối " · ", danh sách = ", " (có cấu trúc: "; "). */
function inlineText(value: unknown, depth: number): string {
  if (!isStructured(value)) return scalarText(value);
  if (Array.isArray(value)) {
    const { shown, more } = capped(value);
    const parts = shown.map((v) => (isStructured(v) && !Array.isArray(v) ? inlineText(v, depth + 1) : partText(v, depth + 1)));
    return [parts.join(shown.some(isStructured) ? "; " : ", "), more].filter(Boolean).join(" ");
  }
  return Object.values(value).filter(present).map((v) => partText(v, depth + 1)).join(" · ");
}

/** Phần tử lồng: danh sách giá trị đơn giữ nguyên, cấu trúc khác bọc "(…)" để không lẫn với cha. */
function partText(value: unknown, depth: number): string {
  if (isStructured(value) && depth > RESULT_CELL_MAX_DEPTH) return "…";
  return isStructured(value) && !isScalarList(value) ? `(${inlineText(value, depth)})` : inlineText(value, depth);
}

/**
 * Một ô bảng kết quả → chữ hiển thị (thuần, có test). Giá trị đơn: số theo ngôn ngữ, đúng/sai =
 * Có/Không, chuỗi nguyên văn. Có cấu trúc (#1826): danh sách đối tượng = MỖI MỤC MỘT DÒNG (các giá
 * trị nối " · ", vd "Tiền mặt · 16.055.000"); danh sách giá trị đơn nối ", "; đối tượng = các giá trị
 * nối " · "; tối đa `RESULT_CELL_MAX_ITEMS` mục / `RESULT_CELL_MAX_DEPTH` tầng. Chỉ là chữ (React text).
 */
export function formatResultCell(value: unknown): string {
  if (!isStructured(value)) return scalarText(value);
  if (!present(value)) return t(MSG.missing);
  if (Array.isArray(value) && value.some(isStructured)) {
    const { shown, more } = capped(value);
    return [...shown.map((v) => inlineText(v, 1)), more].filter(Boolean).join("\n");
  }
  return inlineText(value, 0);
}

/** Lớp chữ của ô: số canh phải; ô có cấu trúc giữ xuống dòng giữa các mục. */
export function resultCellClass(value: unknown): string {
  if (typeof value === "number") return "whitespace-nowrap px-2 py-1 text-right tabular-nums text-ink";
  if (isStructured(value)) return "whitespace-pre-line px-2 py-1 text-ink";
  if (typeof value === "string" && value.length > LONG_TEXT_MIN_LENGTH) {
    return "min-w-[16rem] max-w-[28rem] whitespace-normal break-words px-2 py-1 text-ink";
  }
  return "px-2 py-1 text-ink";
}

/** Chuỗi dài hơn ngưỡng này được coi là chữ dài (câu lý do): có độ rộng tối thiểu. */
const LONG_TEXT_MIN_LENGTH = 40;

/** Nhãn cột thứ `index`: nhãn khai (`column_labels`) hoặc tên cột gốc. */
export function resultHeader(table: RunSummaryResultTable, index: number): string {
  const label = table.column_labels?.[index];
  return typeof label === "string" && label !== "" ? label : table.columns[index];
}

/**
 * Cột thứ `index` đọc từ trang web trên máy người dùng: server đặt `column_sources[index] = "page"`
 * (spec cowork-untrusted-page-content R-5). Vắng trường / giá trị khác ⇒ không (vẽ như cũ).
 */
export function isPageColumn(table: RunSummaryResultTable, index: number): boolean {
  return table.column_sources?.[index] === "page";
}

/** Nhãn "từ trang web" cạnh tên cột — chữ thật (trình đọc màn hình đọc cùng tên cột), không chỉ màu. */
export function PageSourceTag() {
  return (
    <span className="ml-1 whitespace-nowrap rounded border border-line px-1 text-[10px] font-normal text-muted"
      data-testid="result-page-source">
      {t(MSG.pageSource)}
    </span>
  );
}

/**
 * Chữ của một ô: nhãn giá trị khai (`value_labels[cột][giá trị thô]`) rồi `formatResultCell`.
 * Khớp chuỗi đúng nguyên văn; số nguyên so theo dạng chuỗi; không khớp ⇒ giá trị thô (cùng luật
 * với Cowork `RunResultTablesView`).
 */
export function resultCellText(table: RunSummaryResultTable, column: string, value: unknown): string {
  const labels = table.value_labels?.[column];
  if (labels && (typeof value === "string" || Number.isInteger(value))) {
    const key = String(value);
    if (Object.prototype.hasOwnProperty.call(labels, key)) return labels[key];
  }
  return formatResultCell(value);
}

/** Link "Còn N dòng — xem chi tiết" (N = tổng − số dòng đang hiện); không còn dòng ⇒ không vẽ. */
export function MoreRowsLink({ runId, hidden }: { runId: string; hidden: number }) {
  if (hidden <= 0) return null;
  return (
    <Link to={`/runs/${encodeURIComponent(runId)}`} className="text-xs font-semibold text-accent hover:underline">
      {t(MSG.moreRows, { count: fmtNumber(hidden) })}
    </Link>
  );
}

export interface ResultTableProps {
  table: RunSummaryResultTable;
  /** Chỉ hiện tối đa ngần này dòng (tin chat); vắng ⇒ hiện mọi dòng server gửi (trang lượt chạy). */
  maxRows?: number;
  /** Có ⇒ dòng bị ẩn / bảng quá trần dẫn link tới `/runs/:id`. */
  runId?: string;
}

export function ResultTable({ table, maxRows, runId }: ResultTableProps) {
  const headingId = useId();
  const note = table.status === "succeeded" ? null : (STATUS_NOTE[table.status] ?? MSG.notDone);
  const rows = maxRows === undefined ? table.rows : table.rows.slice(0, maxRows);
  const chat = maxRows !== undefined && runId !== undefined;
  return (
    <section className="flex flex-col gap-2">
      <h3 id={headingId} className="text-sm font-semibold text-ink" data-i18n="user-content">{table.title}</h3>
      {note ? (
        table.status === TOO_LARGE_FOR_CHAT && runId ? (
          <Link to={`/runs/${encodeURIComponent(runId)}`} className="text-sm text-accent hover:underline">{t(note)}</Link>
        ) : (
          <p className="text-sm text-muted">{t(note)}</p>
        )
      ) : rows.length === 0 ? (
        <p className="text-sm text-muted">{t(MSG.empty)}</p>
      ) : (
        <div className="scrollbar-ui max-h-[60vh] overflow-auto rounded-xl border border-line"
          role="region" aria-labelledby={headingId} tabIndex={0}>
          <table className="w-full border-collapse text-xs" data-i18n="user-content">
            <thead className="sticky top-0 bg-card-2">
              <tr>
                {table.columns.map((column, c) => (
                  <th key={column} scope="col"
                    className="whitespace-nowrap border-b border-line px-2 py-1.5 text-left font-semibold text-ink">
                    {resultHeader(table, c)}
                    {isPageColumn(table, c) && <PageSourceTag />}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, r) => (
                <tr key={r} className="border-b border-line last:border-0">
                  {table.columns.map((column, c) => (
                    <td key={column} className={resultCellClass(row[c])}>
                      {resultCellText(table, column, row[c])}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {!note && chat && <MoreRowsLink runId={runId} hidden={table.row_count - rows.length} />}
      {!note && !chat && table.truncated && (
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
        {results.map((table) => <ResultTable key={table.step_id} table={table} />)}
      </div>
    </Card>
  );
}
