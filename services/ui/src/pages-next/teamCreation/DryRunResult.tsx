// R-06 dry-run result rendering + R-10 golden-fixture verdict. Extracted from
// OpChainEditor.tsx (spec teams-new-intake-mapping-layer R-06/R-10) so the editor file
// stays under the 500-LOC guardrail. Pure presentation — every data-testid preserved.
import { useState, useMemo } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { CheckCircle2, XCircle, AlertTriangle, Target, ChevronRight } from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import type { IntakeDryRunResult, IntakeDryRunOpResult, IntakeGoldenDiff } from '@/lib/api';
import { PickerLabel, stringifyCell } from './opChainUi';

// ── R-06 dry-run result: NOT-READY issues, per-agent honest status, and the per-op
// preview (table after EACH op) with a precise inline error. ──
export function DryRunResult({ result }: { result: IntakeDryRunResult }) {
  // A refusal (build not ready) — surface the issues to resolve first, never a green.
  if (!result.ok) {
    return (
      <div className="space-y-1.5" data-testid="dry-run-not-ready">
        <p className="flex items-center gap-2 text-sm text-status-warn-text">
          <AlertTriangle className="h-4 w-4 shrink-0" strokeWidth={1.75} aria-hidden="true" />
          <FormattedMessage
            id="team_creation.intake.dryRun.notReady"
            defaultMessage="Chưa thể chạy thử — cần điền đủ tham số trước."
          />
        </p>
        <ul className="space-y-1 list-disc pl-5 text-sm text-ink" data-testid="dry-run-issues">
          {(result.issues ?? []).map((iss, i) => <li key={i}>{iss}</li>)}
        </ul>
      </div>
    );
  }

  const perAgent = result.per_agent ?? [];
  const perOp = result.preview?.per_op ?? [];
  const final = result.preview?.final ?? null;
  const golden = result.preview?.golden ?? null;

  return (
    <div className="space-y-3" data-testid="dry-run-result" data-overall={result.overall_status}>
      {/* processed sample files — a .zip is surfaced as its EXTRACTED members (OQ-1), so
          the user sees what the archive unpacked to, not just the .zip chip. */}
      {(result.sample_files ?? []).length > 0 && (
        <p className="text-[11px] text-muted-foreground" data-testid="dry-run-sample-files">
          <FormattedMessage
            id="team_creation.intake.dryRun.processedFiles"
            defaultMessage="Đã xử lý {n} tệp mẫu:"
            values={{ n: (result.sample_files ?? []).length }}
          />
          {' '}
          {(result.sample_files ?? []).join(', ')}
        </p>
      )}

      {/* matched inputs — which run-input names a sample bound to. */}
      {(result.matched_inputs ?? []).length > 0 && (
        <p className="text-[11px] text-muted-foreground" data-testid="dry-run-matched">
          <FormattedMessage id="team_creation.intake.dryRun.matched" defaultMessage="Đã khớp dữ liệu mẫu với:" />
          {' '}
          {(result.matched_inputs ?? []).join(', ')}
        </p>
      )}

      {/* per-agent honest verdict (executed / simulated). */}
      {perAgent.length > 0 && (
        <ul className="space-y-1 list-none" data-testid="dry-run-per-agent">
          {perAgent.map((a) => {
            const ok = a.status === 'pass';
            const simulated = a.status === 'simulated' || a.mode === 'simulated';
            return (
              <li key={a.agent_id} data-testid={`dry-run-agent-${a.agent_id}`} data-status={a.status} className="flex items-start gap-2 text-sm">
                {ok
                  ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-status-ok-text" strokeWidth={1.75} aria-hidden="true" />
                  : simulated
                    ? <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-status-warn-text" strokeWidth={1.75} aria-hidden="true" />
                    : <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-status-err-text" strokeWidth={1.75} aria-hidden="true" />}
                <span className="text-ink">
                  {a.name}
                  {simulated && (
                    <Badge variant="outline" className="ml-2 text-[10px] px-1.5 py-0 bg-status-warn-bg text-status-warn-text border-status-warn-border">
                      <FormattedMessage id="team_creation.intake.dryRun.simulated" defaultMessage="Mô phỏng" />
                    </Badge>
                  )}
                  {a.error && <span className="block text-xs text-status-err-text">{a.error}</span>}
                </span>
              </li>
            );
          })}
        </ul>
      )}

      {/* per-op preview — the table after EACH op (R-06). */}
      <div className="space-y-2" data-testid="dry-run-per-op">
        <PickerLabel id="team_creation.intake.dryRun.perOp" defaultMessage="Bảng sau mỗi phép" />
        {perOp.length === 0 && (
          <p className="text-xs text-muted-foreground"><FormattedMessage id="team_creation.intake.opChain.empty" defaultMessage="Chưa có phép biến đổi nào." /></p>
        )}
        {perOp.map((step, i) => <OpPreview key={`${step.op_id}-${i}`} step={step} index={i} />)}
      </div>

      {/* the terminal op-chain output. */}
      {final && (
        <div data-testid="dry-run-final">
          <PickerLabel id="team_creation.intake.dryRun.final" defaultMessage="Kết quả cuối" />
          <FrameTable rows={final.rows} columns={final.columns} sample_rows={final.sample_rows} />
        </div>
      )}

      {/* R-10 golden-fixture verdict — present only when an expected output was uploaded. */}
      {golden && <GoldenResult golden={golden} />}

      {result.preview?.truncated && (
        <p className="text-[11px] text-muted-foreground" data-testid="dry-run-truncated">
          <AlertTriangle className="inline h-3 w-3 mr-1" aria-hidden="true" />
          {result.preview.note || (
            <FormattedMessage id="team_creation.intake.dryRun.truncated" defaultMessage="Đã giới hạn mẫu để chạy thử nhanh (cắt bớt dòng)." />
          )}
        </p>
      )}
    </div>
  );
}

// ── R-10 golden-fixture verdict: a match% badge + 3 COLLAPSIBLE discrepancy lists
// (missing / extra / value-differs). HONEST: a key_error (match_pct === null) renders the
// error instead of a false %; a non-unique key surfaces a caution. Each bucket header
// shows its count and stays collapsed when empty (no clutter for a clean 100% match). ──
function GoldenResult({ golden }: { golden: IntakeGoldenDiff }) {
  const intl = useIntl();
  const keyError = golden.match_pct === null ? (golden.key_error || '') : '';
  // The badge tone tracks the match: green at 100%, amber below, neutral on a key_error.
  const pct = golden.match_pct;
  const fullMatch = pct === 100;
  const badgeCls = keyError
    ? 'bg-status-err-bg text-status-err-text border-status-err-border'
    : fullMatch
      ? 'bg-status-ok-bg text-status-ok-text border-status-ok-border'
      : 'bg-status-warn-bg text-status-warn-text border-status-warn-border';

  const missing = golden.missing ?? [];
  const extra = golden.extra ?? [];
  const valueDiffers = golden.value_differs ?? [];

  return (
    <section
      className="rounded-md border border-line-soft bg-paper-2/40 p-3 space-y-2.5"
      data-testid="golden-result"
      data-match={pct === null ? 'key_error' : String(pct)}
      aria-labelledby="golden-result-heading"
    >
      <div className="flex items-center gap-2">
        <Target className="h-4 w-4 text-accent shrink-0" strokeWidth={1.75} aria-hidden="true" />
        <h5 id="golden-result-heading" className="text-sm font-semibold text-ink">
          <FormattedMessage id="team_creation.intake.golden.title" defaultMessage="Đối chiếu với kết quả mong muốn" />
        </h5>
        {/* The match% badge — OR a "could not compare" pill on a key_error. */}
        <Badge
          variant="outline"
          className={`ml-auto text-[11px] px-2 py-0.5 font-semibold ${badgeCls}`}
          data-testid="golden-match-badge"
        >
          {keyError
            ? <FormattedMessage id="team_creation.intake.golden.keyError" defaultMessage="Không so khớp được: {error}" values={{ error: keyError }} />
            : <FormattedMessage id="team_creation.intake.golden.match" defaultMessage="Khớp {pct}%" values={{ pct: pct ?? 0 }} />}
        </Badge>
      </div>

      {/* On a key_error there are no buckets — the badge already carries the honest reason. */}
      {!keyError && (
        <>
          <p className="text-xs text-muted-foreground" data-testid="golden-summary">
            <FormattedMessage
              id="team_creation.intake.golden.summary"
              defaultMessage="Khớp {pct}% — {missing} dòng thiếu, {extra} dòng thừa, {differ} dòng lệch giá trị"
              values={{ pct: pct ?? 0, missing: missing.length, extra: extra.length, differ: valueDiffers.length }}
            />
          </p>

          {golden.key_warning && (
            <p className="flex items-start gap-1.5 text-xs text-status-warn-text" role="alert" data-testid="golden-key-warning">
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" strokeWidth={1.75} aria-hidden="true" />
              <span>
                <FormattedMessage id="team_creation.intake.golden.keyWarning" defaultMessage="{warning}" values={{ warning: golden.key_warning }} />
              </span>
            </p>
          )}

          <GoldenBucket
            testid="golden-missing"
            label={intl.formatMessage({ id: 'team_creation.intake.golden.missing', defaultMessage: 'Dòng thiếu (có trong mong muốn, không có trong kết quả)' })}
            rows={missing}
          />
          <GoldenBucket
            testid="golden-extra"
            label={intl.formatMessage({ id: 'team_creation.intake.golden.extra', defaultMessage: 'Dòng thừa (có trong kết quả, không có trong mong muốn)' })}
            rows={extra}
          />
          <GoldenValueDiffBucket rows={valueDiffers} />

          {golden.truncated && (
            <p className="text-[11px] text-muted-foreground" data-testid="golden-truncated">
              <AlertTriangle className="inline h-3 w-3 mr-1" aria-hidden="true" />
              <FormattedMessage id="team_creation.intake.golden.truncated" defaultMessage="Một số dòng lệch đã bị cắt bớt (giới hạn để chạy thử nhanh)." />
            </p>
          )}
        </>
      )}
    </section>
  );
}

// A collapsible discrepancy list for the missing/extra buckets — each row is the raw
// key-column values (the user recognises the row). Disabled (no toggle) when empty.
function GoldenBucket({ testid, label, rows }: { testid: string; label: string; rows: Array<Record<string, unknown>> }) {
  const [open, setOpen] = useState(false);
  const count = rows.length;
  // Union of the key columns across the surfaced rows (stable order of first appearance).
  const cols = useMemo(() => {
    const seen = new Set<string>();
    const out: string[] = [];
    for (const r of rows) for (const k of Object.keys(r)) { if (!seen.has(k)) { seen.add(k); out.push(k); } }
    return out;
  }, [rows]);

  return (
    <div data-testid={testid} data-count={count} className="rounded border border-line-soft/70 bg-paper">
      <button
        type="button"
        className="flex w-full items-center gap-2 px-2.5 py-1.5 text-left text-xs disabled:cursor-default"
        data-testid={`${testid}-toggle`}
        aria-expanded={open}
        disabled={count === 0}
        onClick={() => setOpen((v) => !v)}
      >
        <ChevronRight className={`h-3.5 w-3.5 shrink-0 text-muted-foreground transition-transform ${open ? 'rotate-90' : ''}`} aria-hidden="true" />
        <span className="font-medium text-ink">{label}</span>
        <Badge variant="outline" className="ml-auto text-[10px] px-1.5 py-0">{count}</Badge>
      </button>
      {open && count > 0 && (
        <div className="overflow-x-auto border-t border-line-soft/60 px-2.5 py-1.5" data-testid={`${testid}-rows`}>
          <table className="w-full text-[11px] border-collapse">
            <thead>
              <tr>
                {cols.map((c) => (
                  <th key={c} className="border-b border-line-soft px-1.5 py-1 text-left font-medium text-muted-foreground whitespace-nowrap">{c}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, ri) => (
                <tr key={ri}>
                  {cols.map((c) => (
                    <td key={c} className="border-b border-line-soft/60 px-1.5 py-1 text-ink whitespace-nowrap">{stringifyCell(row[c])}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

// The value-differs bucket has a richer row shape (key + col + actual vs expected),
// so it renders its own table rather than the generic key-row table.
function GoldenValueDiffBucket({ rows }: { rows: IntakeGoldenDiff['value_differs'] }) {
  const [open, setOpen] = useState(false);
  const count = rows.length;
  // The key columns shown for context (union across the surfaced diff rows' key maps).
  const keyCols = useMemo(() => {
    const seen = new Set<string>();
    const out: string[] = [];
    for (const r of rows) for (const k of Object.keys(r.key ?? {})) { if (!seen.has(k)) { seen.add(k); out.push(k); } }
    return out;
  }, [rows]);

  return (
    <div data-testid="golden-value-differs" data-count={count} className="rounded border border-line-soft/70 bg-paper">
      <button
        type="button"
        className="flex w-full items-center gap-2 px-2.5 py-1.5 text-left text-xs disabled:cursor-default"
        data-testid="golden-value-differs-toggle"
        aria-expanded={open}
        disabled={count === 0}
        onClick={() => setOpen((v) => !v)}
      >
        <ChevronRight className={`h-3.5 w-3.5 shrink-0 text-muted-foreground transition-transform ${open ? 'rotate-90' : ''}`} aria-hidden="true" />
        <span className="font-medium text-ink">
          <FormattedMessage id="team_creation.intake.golden.valueDiffers" defaultMessage="Giá trị lệch (cùng khoá, khác giá trị)" />
        </span>
        <Badge variant="outline" className="ml-auto text-[10px] px-1.5 py-0">{count}</Badge>
      </button>
      {open && count > 0 && (
        <div className="overflow-x-auto border-t border-line-soft/60 px-2.5 py-1.5" data-testid="golden-value-differs-rows">
          <table className="w-full text-[11px] border-collapse">
            <thead>
              <tr>
                {keyCols.map((c) => (
                  <th key={`k-${c}`} className="border-b border-line-soft px-1.5 py-1 text-left font-medium text-muted-foreground whitespace-nowrap">{c}</th>
                ))}
                <th className="border-b border-line-soft px-1.5 py-1 text-left font-medium text-muted-foreground whitespace-nowrap">
                  <FormattedMessage id="team_creation.intake.golden.col" defaultMessage="Cột" />
                </th>
                <th className="border-b border-line-soft px-1.5 py-1 text-left font-medium text-muted-foreground whitespace-nowrap">
                  <FormattedMessage id="team_creation.intake.golden.actual" defaultMessage="Kết quả" />
                </th>
                <th className="border-b border-line-soft px-1.5 py-1 text-left font-medium text-muted-foreground whitespace-nowrap">
                  <FormattedMessage id="team_creation.intake.golden.expected" defaultMessage="Mong muốn" />
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row, ri) => (
                <tr key={ri}>
                  {keyCols.map((c) => (
                    <td key={`k-${c}`} className="border-b border-line-soft/60 px-1.5 py-1 text-ink whitespace-nowrap">{stringifyCell(row.key?.[c])}</td>
                  ))}
                  <td className="border-b border-line-soft/60 px-1.5 py-1 text-ink whitespace-nowrap font-medium">{row.col}</td>
                  <td className="border-b border-line-soft/60 px-1.5 py-1 text-status-err-text whitespace-nowrap">{stringifyCell(row.actual)}</td>
                  <td className="border-b border-line-soft/60 px-1.5 py-1 text-status-ok-text whitespace-nowrap">{stringifyCell(row.expected)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

// One op's "after" panel: status header (ok/error/simulated) + the resulting frame,
// or the precise inline error (never a silent green) / the simulated stand-in note.
function OpPreview({ step, index }: { step: IntakeDryRunOpResult; index: number }) {
  const isError = step.status === 'error';
  const isSimulated = step.status === 'simulated';
  return (
    <div
      data-testid={`dry-run-op-${index}`}
      data-status={step.status}
      className={`rounded-md border px-3 py-2 ${isError ? 'border-status-err-border bg-status-err-bg/20' : 'border-line-soft bg-paper-2/30'}`}
    >
      <div className="flex items-center gap-2 text-xs">
        <span className="text-muted-foreground">{index + 1}.</span>
        <Badge variant="outline" className="text-[10px] px-1.5 py-0">{step.kind}</Badge>
        <span className="text-ink truncate">{step.agent_name}</span>
        {step.rows !== undefined && (
          <span className="ml-auto text-[10px] text-muted-foreground">
            <FormattedMessage id="team_creation.intake.dryRun.rows" defaultMessage="{n} dòng" values={{ n: step.rows }} />
          </span>
        )}
      </div>

      {isError && step.error && (
        <p className="mt-1 text-xs text-status-err-text" role="alert" data-testid={`dry-run-op-error-${index}`}>
          <FormattedMessage id="team_creation.intake.dryRun.error" defaultMessage="Lỗi" />: {step.error}
        </p>
      )}
      {isSimulated && step.detail && (
        <p className="mt-1 text-xs text-status-warn-text" data-testid={`dry-run-op-detail-${index}`}>{step.detail}</p>
      )}
      {!isError && step.columns && step.columns.length > 0 && (
        <FrameTable rows={step.rows ?? 0} columns={step.columns} sample_rows={step.sample_rows ?? []} />
      )}
    </div>
  );
}

// A compact preview table: the column headers + a few sample rows. Values are
// stringified defensively (cells may be numbers / null / nested).
function FrameTable({ columns, sample_rows }: { rows: number; columns: string[]; sample_rows: Array<Record<string, unknown>> }) {
  const cols = columns.slice(0, 12); // bound the rendered width (OQ-3 spirit)
  return (
    <div className="mt-1 overflow-x-auto">
      <table className="w-full text-[11px] border-collapse">
        <thead>
          <tr>
            {cols.map((c) => (
              <th key={c} className="border-b border-line-soft px-1.5 py-1 text-left font-medium text-muted-foreground whitespace-nowrap">{c}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sample_rows.slice(0, 5).map((row, ri) => (
            <tr key={ri}>
              {cols.map((c) => (
                <td key={c} className="border-b border-line-soft/60 px-1.5 py-1 text-ink whitespace-nowrap">{stringifyCell(row[c])}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
