/**
 * The result of "Chạy thử" (spec teach-recorded-workflow-e2e R-6): the verdict,
 * where it failed (step N, with a screenshot on the server), the expected ↔
 * actual diff and the first rows of the downloaded file. Presentational.
 */
import { CheckCircle2, XCircle } from "lucide-react";

import { type TestReplay, describeTestReplay, diffLines } from "../deviceStep";

export function TestReplayResult({ replay }: { replay: TestReplay }) {
  const ok = replay.verdict === "pass";
  const diff = diffLines(replay);
  const preview = replay.preview;
  return (
    <div data-testid="test-replay-result" data-verdict={replay.verdict} data-stale={String(replay.stale)}
      className="mt-2 flex flex-col gap-2 rounded-xl border border-line bg-card-2 p-3">
      <p role="status" className={`flex items-center gap-1.5 text-sm font-medium ${ok && !replay.stale ? "text-status-ok" : replay.verdict === "pending" ? "text-ink" : "text-status-err"}`}>
        {ok ? <CheckCircle2 className="h-4 w-4" aria-hidden="true" /> : replay.verdict !== "pending" && <XCircle className="h-4 w-4" aria-hidden="true" />}
        {describeTestReplay(replay)}
      </p>
      {replay.file?.filename && (
        <p className="text-xs text-muted" data-testid="test-replay-file">Tệp: {replay.file.filename}</p>
      )}
      {diff.length > 0 && (
        <ul className="flex flex-col gap-0.5 text-xs" data-testid="test-replay-diff">
          {diff.map((line) => (
            <li key={line.label} data-ok={String(line.ok)} className={line.ok ? "text-status-ok" : "text-status-err"}>
              {line.ok ? "✓" : "✗"} {line.label}
            </li>
          ))}
        </ul>
      )}
      {preview && preview.columns.length > 0 && (
        <div className="relative overflow-x-auto">
          <table className="min-w-full text-xs" data-testid="test-replay-preview">
            <caption className="sr-only">Xem trước dữ liệu tải về</caption>
            <thead>
              <tr>{preview.columns.map((c) => <th key={c} scope="col" className="px-2 py-1 text-left font-semibold text-ink">{c}</th>)}</tr>
            </thead>
            <tbody>
              {preview.rows.slice(0, 5).map((row, r) => (
                <tr key={r} className="border-t border-line">
                  {row.map((cell, c) => <td key={c} className="px-2 py-1 text-muted">{cell === null ? "" : String(cell)}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
