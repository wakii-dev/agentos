/**
 * Bảng kết quả NGAY trong tin chat về lượt chạy (spec chat-run-result-tables R-4 / §5) — dùng
 * chung cho kb-chat (`IntentCards`, thẻ `run_result`) và chat Dạy việc (`TeachRunResultCard`).
 * Presentational: dữ liệu là `results` của thẻ / `GET /runs/{id}/summary` (cùng nguồn với trang
 * lượt chạy), FE chỉ vẽ — không tính lại số, không đổi chữ.
 *
 * Bố cục (B 04/11):
 *  - bảng 1 khai `headline_column` ⇒ mỗi dòng = "Kết luận: <ô>" NGUYÊN VĂN (R-3 — không áp
 *    `value_labels`) + các `key_columns` (nhãn cột: giá trị, có áp nhãn giá trị); không khai / bước không thành công ⇒ vẽ như bảng thường;
 *  - bảng 2 đủ cột; bảng 3+ thu gọn trong `<details>` (mở bằng tay, bàn phím sẵn);
 *  - mỗi bảng ≤ `CHAT_RESULT_MAX_ROWS` dòng, dư ⇒ "Còn N dòng — xem chi tiết" tới `/runs/:id`.
 * Không có bảng ⇒ không vẽ gì (thẻ cũ / quy trình không khai `result_steps` như trước).
 */
import { useId } from "react";
import { defineMessages, t } from "@/lib/i18n";
import { fmtNumber } from "@/lib/format";
import type { RunSummaryResultTable } from "@/lib/teachRunResultApi";
import {
  MoreRowsLink, PageSourceTag, ResultTable, formatResultCell, isPageColumn, isStructured,
  resultCellText, resultHeader,
} from "@/components/runs/RunResultTables";

/** Mirror `services/runtime/ai/chat_card_run_result.py :: CHAT_RESULT_MAX_ROWS`. */
export const CHAT_RESULT_MAX_ROWS = 20;

const MSG = defineMessages({
  region: { id: "work.runs.chat-results.region", defaultMessage: "Kết quả trong tin", description: "Nhãn vùng (aria-label) các bảng kết quả lượt chạy trong một tin chat" },
  conclusion: { id: "work.runs.chat-results.conclusion", defaultMessage: "Kết luận: {text}", description: "Dòng kết luận của bảng kết quả đầu trong tin chat; {text} = câu kết luận nguyên văn của lượt chạy" },
  moreTables: { id: "work.runs.chat-results.more-tables", defaultMessage: "Xem thêm {count} bảng", description: "Nút mở các bảng kết quả còn lại (thu gọn) trong tin chat; {count} = số bảng" },
});

/**
 * Bảng đầu có vẽ được dạng "Kết luận" không: thành công, có dòng, cột kết luận có trong `columns`
 * (bảng rỗng ⇒ `ResultTable` nói "Bảng không có dòng nào." — cùng luật Cowork).
 */
function headlineIndex(table: RunSummaryResultTable): number {
  if (table.status !== "succeeded" || !table.headline_column || table.rows.length === 0) return -1;
  return table.columns.indexOf(table.headline_column);
}

function ConclusionTable({ table, runId, headline }: {
  table: RunSummaryResultTable; runId: string; headline: number;
}) {
  const headingId = useId();
  const keys = (table.key_columns ?? [])
    .map((column) => table.columns.indexOf(column))
    .filter((index) => index >= 0);
  const rows = table.rows.slice(0, CHAT_RESULT_MAX_ROWS);
  return (
    <section className="flex flex-col gap-2" aria-labelledby={headingId} data-result="conclusion">
      <h3 id={headingId} className="text-sm font-semibold text-ink" data-i18n="user-content">{table.title}</h3>
      {rows.map((row, r) => (
        <div key={r} className="rounded-xl border border-line bg-card-2 px-3 py-2">
          <p className="text-sm font-semibold text-ink">
            {t(MSG.conclusion, { text: formatResultCell(row[headline]) })}
          </p>
          {keys.length > 0 && (
            <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs" data-i18n="user-content">
              {keys.map((index) => (
                <div key={table.columns[index]} className="contents">
                  <dt className="text-muted">
                    {resultHeader(table, index)}
                    {isPageColumn(table, index) && <PageSourceTag />}
                  </dt>
                  <dd className={typeof row[index] === "number" ? "tabular-nums text-ink"
                    : isStructured(row[index]) ? "whitespace-pre-line text-ink" : "text-ink"}>
                    {resultCellText(table, table.columns[index], row[index])}
                  </dd>
                </div>
              ))}
            </dl>
          )}
        </div>
      ))}
      <MoreRowsLink runId={runId} hidden={table.row_count - rows.length} />
    </section>
  );
}

function ChatTable({ table, runId }: { table: RunSummaryResultTable; runId: string }) {
  return <ResultTable table={table} maxRows={CHAT_RESULT_MAX_ROWS} runId={runId} />;
}

export function ChatRunResults({ results, runId }: {
  results: readonly RunSummaryResultTable[] | null | undefined; runId: string;
}) {
  if (!results?.length) return null;
  const [first, second, ...rest] = results;
  const headline = headlineIndex(first);
  return (
    <section className="flex flex-col gap-4" aria-label={t(MSG.region)} data-card="run_result">
      {headline >= 0
        ? <ConclusionTable table={first} runId={runId} headline={headline} />
        : <ChatTable table={first} runId={runId} />}
      {second && <ChatTable table={second} runId={runId} />}
      {rest.length > 0 && (
        <details className="rounded-xl border border-line-soft bg-card px-3 py-2">
          <summary className="cursor-pointer text-sm font-medium text-muted">
            {t(MSG.moreTables, { count: fmtNumber(rest.length) })}
          </summary>
          <div className="mt-3 flex flex-col gap-4">
            {rest.map((table) => <ChatTable key={table.step_id} table={table} runId={runId} />)}
          </div>
        </details>
      )}
    </section>
  );
}
