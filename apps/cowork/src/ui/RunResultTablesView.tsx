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
 * A column the server marks `column_sources = "page"` gets "từ trang web" next to its name
 * (spec cowork-untrusted-page-content R-5); no field ⇒ drawn as before.
 * Every string reaches the DOM as text (cards.ts invariant 2).
 */
import { useCallback, useState } from "react";

import { ErrorNote } from "@/components/ui";

import { isPortalPath, type RunResultTable } from "../cards";
import { isDesktopHost, portalOpen } from "../ipc";
import { RunResultTally } from "./RunResultTally";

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

/**
 * Display caps of a structured cell (#1826): at most this many items per list (the rest ⇒
 * "(+N mục)"), nesting deeper than this ⇒ "…". Mirrors the Portal `RunResultTables.tsx`.
 */
export const RESULT_CELL_MAX_ITEMS = 10;
export const RESULT_CELL_MAX_DEPTH = 3;

/** The cell is a list / object (not a scalar). */
export function isStructured(value: unknown): value is object {
  return value !== null && typeof value === "object";
}

function scalarText(value: unknown): string {
  if (value === null || value === undefined || value === "") return "chưa có";
  if (typeof value === "boolean") return value ? "Có" : "Không";
  if (typeof value === "number") return NUMBER.format(value);
  return String(value);
}

/** Worth showing: drops absent values and empty lists / objects inside a structure. */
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
    more: hidden > 0 ? `(+${NUMBER.format(hidden)} mục)` : "",
  };
}

const isScalarList = (value: unknown) => Array.isArray(value) && !value.some(isStructured);

/** One value on ONE line: an object's values joined " · ", a list ", " ("; " when nested). */
function inlineText(value: unknown, depth: number): string {
  if (!isStructured(value)) return scalarText(value);
  if (Array.isArray(value)) {
    const { shown, more } = capped(value);
    const parts = shown.map((v) => (isStructured(v) && !Array.isArray(v) ? inlineText(v, depth + 1) : partText(v, depth + 1)));
    return [parts.join(shown.some(isStructured) ? "; " : ", "), more].filter(Boolean).join(" ");
  }
  return Object.values(value).filter(present).map((v) => partText(v, depth + 1)).join(" · ");
}

/** A nested part: a list of scalars as is, any other structure in "(…)". */
function partText(value: unknown, depth: number): string {
  if (isStructured(value) && depth > RESULT_CELL_MAX_DEPTH) return "…";
  return isStructured(value) && !isScalarList(value) ? `(${inlineText(value, depth)})` : inlineText(value, depth);
}

/**
 * A raw cell → text, as the run page draws it (no rounding, nothing invented). A list of
 * objects ⇒ ONE LINE PER ITEM (its values joined " · "); a list of scalars ⇒ ", "; an
 * object ⇒ its values joined " · " (#1826 — never raw JSON / "[object Object]").
 */
export function formatCell(value: unknown): string {
  if (!isStructured(value)) return scalarText(value);
  if (!present(value)) return "chưa có";
  if (Array.isArray(value) && value.some(isStructured)) {
    const { shown, more } = capped(value);
    return [...shown.map((v) => inlineText(v, 1)), more].filter(Boolean).join("\n");
  }
  return inlineText(value, 0);
}

/** Column header: the declared label, else the column name. */
export function resultHeader(table: RunResultTable, index: number): string {
  const label = table.column_labels?.[index];
  return typeof label === "string" && label !== "" ? label : table.columns[index];
}

/** Same words as the Portal (`work.runs.result-tables.page-source`). */
export const PAGE_SOURCE_LABEL = "từ trang web";

/** Server set `column_sources[index] = "page"`: the column was read from a web page (R-5). */
export function isPageColumn(table: RunResultTable, index: number): boolean {
  return table.column_sources?.[index] === "page";
}

/** Real text next to the column name (read with it by a screen reader), never colour alone. */
function PageSourceTag() {
  return (
    <span className="ml-1 whitespace-nowrap rounded border border-line px-1 text-[10px] font-normal text-muted"
      data-testid="run-results-page-source">
      {PAGE_SOURCE_LABEL}
    </span>
  );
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
                {isPageColumn(table, c) && <PageSourceTag />}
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
                    ? "whitespace-nowrap px-2 py-1 text-right tabular-nums text-ink"
                    : isStructured(row[c]) ? "whitespace-pre-line px-2 py-1 text-ink"
                      : table.value_labels?.[column] ? "whitespace-nowrap px-2 py-1 font-medium text-ink" : "px-2 py-1 text-ink"}>
                  {present(row[c]) ? resultCellText(table, column, row[c]) : <span className="text-muted">—</span>}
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
                  <dt className="text-muted">
                    {resultHeader(table, index)}
                    {isPageColumn(table, index) && <PageSourceTag />}
                  </dt>
                  <dd className={isStructured(row[index]) ? "whitespace-pre-line text-ink" : "text-ink"}
                    data-key-column={column}>{resultCellText(table, column, row[index])}</dd>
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
      <h4 className="text-sm font-semibold text-ink">{table.title}</h4>
      {!note && headline < 0 && <RunResultTally table={table} />}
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

export function RunResultTablesView({ results, runId }: { results: readonly RunResultTable[]; runId: string }) {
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
