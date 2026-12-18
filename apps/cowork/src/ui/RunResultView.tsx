/**
 * `run_result` — the end-of-shift card (spec teach-recorded-workflow-e2e R-14),
 * drawn the same in the chat, the teach conversation and the live run view.
 *
 * Numbers first and always: they are computed by code. The narrative is shown
 * only when the server verified it; a held one is said to be held, never shown.
 * Every string reaches the DOM as text (cards.ts invariant 2).
 *
 * TaskResult (cowork-sheet-row-enrich R-8/R-9): a run that updated a COPY of the
 * person's file also carries `summary` (rows ok / partly / failed) and `diff`
 * (cell `cũ → mới`); the copy itself is the artifact, offered as "Tải bản đã
 * cập nhật".
 *
 * Two variants (spec cowork-chat-sessions R-3, "một nơi cho kết quả"): `full`
 * (default — the "Lượt chạy" tab, Dạy việc) draws the cell-by-cell table;
 * `summary` (the chat's task block) draws the numbers, the download and
 * "Xem chi tiết", which opens the run in "Lượt chạy" — the table lives there only.
 * No run id on either surface (R-4): it is on `data-run-id` for the e2e lane.
 *
 * `results` (spec chat-run-result-tables R-4): the declared result tables, both
 * variants, drawn by `RunResultTablesView`; a card without it draws as before (R-9).
 */
import { useCallback, useState } from "react";
import { FileSpreadsheet } from "lucide-react";

import { Badge, Button, Card, ErrorNote } from "@/components/ui";

import type { RunResultCard, RunResultDiffRow } from "../cards";
import { artifactDownloadUrl, isDesktopHost } from "../ipc";
import { RunResultTablesView, TOO_LARGE } from "./RunResultTablesView";

/** Generic count names the summary uses (no domain words) → Vietnamese. */
const COUNT_LABEL: Readonly<Record<string, string>> = {
  matched: "Khớp",
  mismatched: "Lệch",
  only_left: "Chỉ có ở bên trái",
  only_right: "Chỉ có ở bên phải",
  rows: "Số dòng",
  // Same names + copy as the server's `run_summary.COUNT_LABELS_VI` (R-4: no raw key on screen).
  unclassified: "Chưa phân loại",
  result_rows: "Số dòng kết quả",
};

export function countLabel(key: string): string {
  return COUNT_LABEL[key] ?? key;
}

const NUMBER = new Intl.NumberFormat("vi-VN");

/** `3/3 dòng đã cập nhật` · `2/3 dòng đã cập nhật · 1 dòng không đọc được` (R-9). */
export function summaryLine(s: NonNullable<RunResultCard["summary"]>): string {
  const parts = [`${NUMBER.format(s.ok)}/${NUMBER.format(s.total)} dòng đã cập nhật`];
  if (s.partial > 0) parts.push(`${NUMBER.format(s.partial)} dòng chỉ cập nhật được một phần`);
  if (s.failed > 0) parts.push(`${NUMBER.format(s.failed)} dòng không đọc được (xem lý do bên dưới)`);
  return parts.join(" · ");
}

/** A number is formatted (`~` when the page rounded it); text is shown verbatim, never `~`. */
function cell(value: number | string | null, approx = false): string {
  if (value === null) return "—";
  if (typeof value === "string") return value;
  const text = NUMBER.format(value);
  return approx ? `~${text}` : text;
}

/** The written value: text (H11 §7, e.g. a video title) is cut visually, full text in `title`. */
function NewCell({ value, approx }: { value: number | string; approx: boolean }) {
  if (typeof value === "number") return <span className="font-semibold">{cell(value, approx)}</span>;
  return (
    <span className="inline-block max-w-[14rem] truncate align-bottom font-semibold" title={value}
      data-testid="run-result-diff-text">{value}</span>
  );
}

/** The value the cell held: a long text (an earlier title) is cut the same way as `NewCell`. */
function OldCell({ value }: { value: number | string | null }) {
  if (typeof value !== "string") return <>{cell(value)}</>;
  return (
    <span className="inline-block max-w-[14rem] truncate align-bottom" title={value}
      data-testid="run-result-diff-old-text">{value}</span>
  );
}

/**
 * The Excel row number a diff row is about: `row_key` is `r<excel_row>`
 * (`services/runtime/sheet_profile.py::row_key`) — `r3` → `3`; anything else ⇒ null.
 */
export function excelRowOf(rowKey: string): number | null {
  const m = /^r(\d+)$/.exec(rowKey);
  return m ? Number(m[1]) : null;
}

/** First rows shown before "Xem tất cả" — a 200-row run must not bury the download. */
const DIFF_PREVIEW_ROWS = 5;

/** `Dòng · Cột · Cũ → Mới · Ghi chú` — what changed in the copy, cell by cell. */
function RunResultDiff({ rows }: { rows: readonly RunResultDiffRow[] }) {
  const [all, setAll] = useState(false);
  const shown = all ? rows : rows.slice(0, DIFF_PREVIEW_ROWS);
  return (
    <div className="flex flex-col gap-1" data-testid="run-result-diff">
      <div className="relative overflow-x-auto">
        <table className="w-full border-collapse text-left text-xs">
          <caption className="sr-only">Các ô đã thay đổi trong bản sao</caption>
          <thead>
            <tr className="border-b border-line text-muted">
              <th scope="col" className="py-1 pr-2 font-medium">Dòng</th>
              <th scope="col" className="py-1 pr-2 font-medium">Cột</th>
              <th scope="col" className="py-1 pr-2 font-medium">Cũ → Mới</th>
              <th scope="col" className="py-1 font-medium">Ghi chú</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((row) => (
              <tr key={`${row.row_key}:${row.field}`} data-row-key={row.row_key} data-field={row.field}
                className="border-b border-line-soft align-top text-ink">
                <td className="py-1 pr-2" data-testid="run-result-diff-row">{excelRowOf(row.row_key) ?? "—"}</td>
                <td className="py-1 pr-2">{row.label}</td>
                <td className="py-1 pr-2 whitespace-nowrap">
                  {row.new === null
                    ? <span className="text-muted"><OldCell value={row.old} /> (giữ nguyên)</span>
                    : <><OldCell value={row.old} /> → <NewCell value={row.new} approx={row.approx} /></>}
                </td>
                <td className="py-1 text-muted">{row.note}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length > DIFF_PREVIEW_ROWS && (
        <button type="button" data-testid="run-result-diff-toggle" onClick={() => setAll((v) => !v)}
          className="self-start rounded text-xs text-accent underline-offset-2 hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
          {all ? "Thu gọn" : `Xem tất cả ${NUMBER.format(rows.length)} thay đổi`}
        </button>
      )}
    </div>
  );
}

/** The chat draws this result's tables itself: none was left out for its size. */
export function drawnWhole(card: RunResultCard): boolean {
  const tables = card.results ?? [];
  return tables.length > 0 && tables.every((table) => table.status !== TOO_LARGE);
}

export type RunResultVariant = "full" | "summary";

export function RunResultView({
  card,
  onDownload,
  variant = "full",
  onOpenDetail,
}: {
  card: RunResultCard;
  /** Tải một file kết quả theo `artifact_id` (chỉ hiện nút khi có). */
  onDownload?: (artifactId: number) => void;
  /** `summary` (chat): no cell table — "Xem chi tiết" opens the run instead. */
  variant?: RunResultVariant;
  /** Opens this run in the "Lượt chạy" tab (desktop only); absent ⇒ no button. */
  onOpenDetail?: (runId: string) => void;
}) {
  const hasDiff = card.diff !== undefined && card.diff.length > 0;
  // The table below shows its own rows: their number alone says nothing more.
  const counts = Object.entries(card.numbers.counts).filter(([key]) => key !== "result_rows" || !drawnWhole(card));
  // The chat draws it inside the task block, which is a card already.
  const Frame = variant === "summary" ? "div" : Card;
  /** The live view has something the chat does not: cell changes, or nothing was drawn here. */
  const hasMore = hasDiff || !drawnWhole(card);
  // A run that wrote an updated copy of the person's file (summary/diff present):
  // its artifact is "the updated file", so the action says exactly that.
  const updatedCopy = card.summary !== undefined || card.diff !== undefined;
  const summary = card.summary ? summaryLine(card.summary) : null;
  const tone = card.summary && card.summary.failed > 0
    ? "bg-status-warn-bg text-status-warn"
    : "bg-status-ok-bg text-status-ok";
  return (
    <Frame className={variant === "summary" ? undefined : "p-4"}>
      <div data-testid="card-run_result" data-card="run_result" data-run-id={card.run_id}
        data-narrative={card.narrative_status} className="flex flex-col gap-2">
        {/* In the chat the block's header already says the run is done. */}
        {variant === "full" && <div><Badge className={tone}>Kết quả ca làm</Badge></div>}
        {summary && <p className="text-sm font-semibold text-ink" data-testid="run-result-summary">{summary}</p>}
        {counts.length > 0 && (
          <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 text-sm" data-testid="run-result-counts">
            {counts.map(([key, value]) => (
              <div key={key} className="contents">
                <dt className="text-muted">{countLabel(key)}</dt>
                <dd className="font-semibold text-ink" data-count={key}>{NUMBER.format(value)}</dd>
              </div>
            ))}
          </dl>
        )}
        {(card.numbers.rules ?? []).length > 0 && (
          <ul className="flex flex-col gap-1 text-xs text-muted" data-testid="run-result-rules">
            {(card.numbers.rules ?? []).map((rule) => (
              <li key={rule.rule_id}>
                {rule.label}: {NUMBER.format(rule.rows_before)} → {NUMBER.format(rule.rows_after)} dòng
              </li>
            ))}
          </ul>
        )}
        {card.results && <RunResultTablesView results={card.results} runId={card.run_id} />}
        {variant === "full" && hasDiff && <RunResultDiff rows={card.diff ?? []} />}
        {card.narrative_status === "verified" && card.narrative && (
          <p className="text-sm text-ink" data-testid="run-result-narrative">{card.narrative}</p>
        )}
        {card.narrative_status === "held" && (
          <p className="text-xs text-muted" data-testid="run-result-held">
            Phần tóm tắt bằng lời chưa kiểm được số liệu nên em giữ lại; các con số trên là kết quả tính.
          </p>
        )}
        {card.artifacts.length > 0 && (
          <ul className="flex flex-col gap-1" data-testid="run-result-artifacts">
            {card.artifacts.map((file) => (
              <li key={file.artifact_id} className="flex items-center gap-1.5 text-sm text-ink">
                <FileSpreadsheet className="h-4 w-4 text-muted" aria-hidden="true" />
                {onDownload ? (
                  <button
                    type="button"
                    data-testid="run-result-download"
                    onClick={() => onDownload(file.artifact_id)}
                    className="rounded text-accent underline-offset-2 hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                  >
                    {updatedCopy ? `Tải bản đã cập nhật · ${file.name}` : `Tải ${file.name}`}
                  </button>
                ) : (
                  file.name
                )}
              </li>
            ))}
          </ul>
        )}
        {variant === "summary" && onOpenDetail && hasMore && (
          <Button variant="ghost" className="self-start px-3 py-1 text-xs" data-testid="run-result-open"
            onClick={() => onOpenDetail(card.run_id)}>
            Xem chi tiết
          </Button>
        )}
        {variant === "summary" && !onOpenDetail && hasDiff && (
          <p className="text-xs text-muted" data-testid="run-result-detail-hint">
            Từng ô đã đổi xem ở tab Lượt chạy trong ứng dụng Cowork.
          </p>
        )}
      </div>
    </Frame>
  );
}

/**
 * The result card wherever no surrounding panel owns a download (the chat, the
 * live run view): on the desktop host the artifact is fetched the one existing
 * way — `artifact_download_url`, the host presigns and opens it (as "Dạy việc"
 * does). The plain-web bundle has no host, so it shows the name only.
 */
export function DownloadableRunResult({ card, variant, onOpenDetail }: {
  card: RunResultCard;
  variant?: RunResultVariant;
  onOpenDetail?: (runId: string) => void;
}) {
  const [error, setError] = useState("");
  const download = useCallback((artifactId: number) => {
    setError("");
    void artifactDownloadUrl(artifactId).catch((e: unknown) => setError(`Chưa tải được file: ${String(e)}`));
  }, []);
  return (
    <div className="flex flex-col gap-2">
      <RunResultView card={card} onDownload={isDesktopHost() ? download : undefined}
        variant={variant} onOpenDetail={onOpenDetail} />
      {error && <ErrorNote message={error} />}
    </div>
  );
}
