/**
 * `run_result.results` — the run's declared result tables inside the chat card
 * (spec chat-run-result-tables R-4, §6). Same layout rule as the Portal
 * (`services/ui-v2/src/components/runs/ChatRunResults.tsx`; AD-5: Cowork is its own
 * app, the shared thing is the card contract):
 *
 * - table 1 declaring `headline_column` ⇒ each row is "Kết luận: <cell>" (the cell
 *   VERBATIM, R-3) + its `key_columns` as label: value; without it ⇒ a plain table;
 * - table 2 ⇒ every column;
 * - tables 3+ ⇒ collapsed under "Xem thêm N bảng";
 * - at most [`CHAT_RESULT_MAX_ROWS`] rows each — the cut is HERE, at render (F-10:
 *   `runLive.ts::summaryCard` copies `results` whole, the Lượt chạy tab gets up to
 *   200 rows from `GET /runs/{id}/summary`); the rest ⇒ "Còn N dòng — xem chi tiết",
 *   which opens the run's Portal page (the host joins the path, `ipc_links.rs`).
 *
 * Column / value labels are definition DATA, shown as given; raw values in `rows`
 * never change — a value label is looked up at draw time, no match ⇒ the raw value.
 * Every string reaches the DOM as text (cards.ts invariant 2).
 */
import { useCallback, useState } from "react";

import { ErrorNote } from "@/components/ui";

import { isPortalPath, type RunResultTable } from "../cards";
import { isDesktopHost, portalOpen } from "../ipc";

/** Mirrors `services/runtime/ai/chat_card_run_result.py::CHAT_RESULT_MAX_ROWS`. */
export const CHAT_RESULT_MAX_ROWS = 20;
/** Mirrors `chat_card_run_result.py::TOO_LARGE` — the table did not fit the card. */
export const TOO_LARGE = "too_large_for_chat";

/** Same sentences as the run page (`RunResultTables.tsx` STATUS_NOTE), plus `too_large_for_chat`. */
const STATUS_NOTE: Readonly<Record<string, string>> = {
  skipped: "Bước này được bỏ qua trong lượt chạy này.",
  failed: "Bước này bị lỗi nên không có bảng kết quả.",
  not_run: "Bước này chưa chạy trong lượt chạy này.",
  no_table: "Bước này không trả về bảng.",
  unreadable: "Không đọc lại được bảng của bước này — thử tải lại trang.",
  [TOO_LARGE]: "Bảng này lớn — xem ở trang lượt chạy.",
};
const NOT_DONE = "Bước này chưa có kết quả.";

export function statusNote(status: string): string | null {
  return status === "succeeded" ? null : (STATUS_NOTE[status] ?? NOT_DONE);
}

const NUMBER = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 20 });

/** A raw cell → text, as the run page draws it (no rounding, nothing invented). */
export function formatCell(value: unknown): string {
  if (value === null || value === undefined || value === "") return "chưa có";
  if (typeof value === "boolean") return value ? "Có" : "Không";
  if (typeof value === "number") return NUMBER.format(value);
  if (typeof value === "string") return value;
  return JSON.stringify(value);
}

/** Column header: the declared label, else the column name. */
export function resultHeader(table: RunResultTable, index: number): string {
  const label = table.column_labels?.[index];
  return typeof label === "string" && label !== "" ? label : table.columns[index];
}

/**
 * A cell → text through the declared value labels: a string matches whole, an
 * integer as its decimal text; any other type never takes a label.
 */
export function resultCellText(table: RunResultTable, column: string, value: unknown): string {
  const labels = table.value_labels?.[column];
  const key = typeof value === "string" ? value : Number.isInteger(value) ? String(value) : null;
  if (labels && key !== null && Object.prototype.hasOwnProperty.call(labels, key)) return labels[key];
  return formatCell(value);
}

/** Rows of the table the run had but the card does not show. */
export function hiddenRows(table: RunResultTable, shown: number): number {
  return Math.max(0, table.row_count - shown);
}

function MoreRows({ runId, count }: { runId: string; count: number }) {
  const [error, setError] = useState("");
  const path = `/runs/${runId}`;
  const open = useCallback(() => {
    setError("");
    void portalOpen(path).catch((e: unknown) => setError(`Chưa mở được trang lượt chạy: ${String(e)}`));
  }, [path]);
  const text = `Còn ${NUMBER.format(count)} dòng — xem chi tiết`;
  if (!isDesktopHost() || !isPortalPath(path)) {
    return <p className="text-xs text-muted" data-testid="run-results-more-rows">{text}</p>;
  }
  return (
    <div className="flex flex-col gap-1">
      <button type="button" data-testid="run-results-more-rows" onClick={open}
        className="self-start rounded text-xs text-accent underline-offset-2 hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
        {text}
      </button>
      {error && <ErrorNote message={error} />}
    </div>
  );
}

function FullTable({ table }: { table: RunResultTable }) {
  const rows = table.rows.slice(0, CHAT_RESULT_MAX_ROWS);
  return (
    <div className="max-h-[60vh] overflow-auto rounded-xl border border-line" role="region"
      aria-label={table.title} tabIndex={0}>
      <table className="w-full border-collapse text-xs">
        <thead className="sticky top-0 bg-card-2">
          <tr>
            {table.columns.map((column, c) => (
              <th key={`${column}:${c}`} scope="col"
                className="whitespace-nowrap border-b border-line px-2 py-1.5 text-left font-semibold text-ink">
                {resultHeader(table, c)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, r) => (
            <tr key={r} className="border-b border-line last:border-0" data-testid="run-results-row">
              {table.columns.map((column, c) => (
                <td key={`${column}:${c}`}
                  className={typeof row[c] === "number"
                    ? "whitespace-nowrap px-2 py-1 text-right tabular-nums text-ink" : "px-2 py-1 text-ink"}>
                  {resultCellText(table, column, row[c])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Table 1 with a declared conclusion column: "Kết luận: …" + the key fields, per row. */
function HeadlineRows({ table, headline }: { table: RunResultTable; headline: number }) {
  const keys = (table.key_columns ?? [])
    .map((column) => ({ column, index: table.columns.indexOf(column) }))
    .filter((k) => k.index >= 0);
  return (
    <ul className="flex flex-col gap-2">
      {table.rows.slice(0, CHAT_RESULT_MAX_ROWS).map((row, r) => (
        <li key={r} className="flex flex-col gap-1" data-testid="run-results-row">
          <p className="text-sm font-semibold text-ink" data-testid="run-results-conclusion">
            Kết luận: {formatCell(row[headline])}
          </p>
          {keys.length > 0 && (
            <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-0.5 text-xs">
              {keys.map(({ column, index }) => (
                <div key={column} className="contents">
                  <dt className="text-muted">{resultHeader(table, index)}</dt>
                  <dd className="text-ink" data-key-column={column}>{resultCellText(table, column, row[index])}</dd>
                </div>
              ))}
            </dl>
          )}
        </li>
      ))}
    </ul>
  );
}

function ResultSection({ table, runId, first }: { table: RunResultTable; runId: string; first: boolean }) {
  const note = statusNote(table.status);
  const headline = first && table.headline_column ? table.columns.indexOf(table.headline_column) : -1;
  const shown = Math.min(table.rows.length, CHAT_RESULT_MAX_ROWS);
  const more = note ? 0 : hiddenRows(table, shown);
  return (
    <section className="flex flex-col gap-1.5" data-testid="run-results-table" data-step-id={table.step_id}
      data-status={table.status}>
      <h4 className="text-xs font-semibold text-ink">{table.title}</h4>
      {note ? (
        <p className="text-xs text-muted" data-testid="run-results-note">{note}</p>
      ) : table.rows.length === 0 ? (
        <p className="text-xs text-muted">Bảng không có dòng nào.</p>
      ) : headline >= 0 ? (
        <HeadlineRows table={table} headline={headline} />
      ) : (
        <FullTable table={table} />
      )}
      {more > 0 && <MoreRows runId={runId} count={more} />}
    </section>
  );
}

export function RunResultTablesView({ results, runId }: {
  results: readonly RunResultTable[];
  runId: string;
}) {
  if (results.length === 0) return null;
  const [head, second, ...rest] = results;
  return (
    <div className="flex flex-col gap-3" role="region" aria-label="Kết quả trong tin" data-testid="run-results">
      <ResultSection table={head} runId={runId} first />
      {second && <ResultSection table={second} runId={runId} first={false} />}
      {rest.length > 0 && (
        <details className="text-xs text-muted" data-testid="run-results-more-tables">
          <summary className="cursor-pointer select-none rounded focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
            Xem thêm {NUMBER.format(rest.length)} bảng
          </summary>
          <div className="mt-2 flex flex-col gap-3">
            {rest.map((table, i) => (
              <ResultSection key={`${table.step_id}:${i}`} table={table} runId={runId} first={false} />
            ))}
          </div>
        </details>
      )}
    </div>
  );
}
