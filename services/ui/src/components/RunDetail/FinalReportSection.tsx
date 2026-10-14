/**
 * FinalReportSection — inline "Kết quả" (Result) card for RunDetail V2.
 *
 * Renders the final report output of a SUCCEEDED run inline so a user can VERIFY
 * the produced report WITHOUT downloading. GET /api/runs/{id} returns `outputs`
 * shaped `{ step_id: { output_name: value } }`; the report output is the value
 * that is a serialized `ReportArtifact` — an object carrying a `frame` array
 * (the row records, `df.to_dict('records')`) plus `columns`, `filename`,
 * `row_count` (see services/runtime/specs/run_agent_spec_exec.py jsonsafe_outputs
 * + operations/base.py ReportArtifact).
 *
 * If no report-shaped output exists (e.g. a non-terminal run, or every output is
 * a plain array of row records), the component renders nothing.
 *
 * Read-only + accessible: a captioned table, capped at MAX_ROWS rows so a large
 * report stays a quick visual check (the full file is the downloadable artifact).
 */
import { useMemo } from 'react';
import { useIntl } from 'react-intl';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';

/** Cap rendered rows so a large report stays a fast visual check (full file = artifact download). */
const MAX_ROWS = 20;

/**
 * The serialized {@link ReportArtifact} shape that arrives on `run.outputs`.
 * `frame` is normally `df.to_dict('records')` (an array of row objects); an EMPTY
 * (0-row) report instead arrives as a frame-envelope that {@link frameRows}
 * resolves back to a row array. `columns` is the ordered column list.
 * `filename`/`row_count` may be null/absent on legacy runs.
 */
interface ReportOutput {
  columns: string[];
  frame: Record<string, unknown>[];
  filename?: string | null;
  row_count?: number | null;
  format?: string | null;
  deliverables?: ReportDeliverable[];
}

interface ReportDeliverable {
  channel?: string | null;
  format?: string | null;
  text?: string | null;
}

interface FinalReportSectionProps {
  /** `run.outputs` from GET /api/runs/{id}: `{ step_id: { output_name: value } }`. */
  outputs?: Record<string, unknown> | null;
}

/**
 * Resolve a serialized `frame` field to its row records. A frame WITH rows arrives
 * as a plain array (`df.to_dict('records')`); a 0-ROW frame that preserved its
 * column schema across the BE transport seam arrives as an inline FRAME-ENVELOPE
 * `{ __kind__: 'agentops.frame_envelope/v1', columns, records: [] }`
 * (services/runtime/perf/table_transport.py — without it an empty report frame
 * dropped its schema). Both resolve to the row array (an envelope's rows ARE its
 * `records`); anything else → null (not a frame).
 */
function frameRows(frame: unknown): Record<string, unknown>[] | null {
  if (Array.isArray(frame)) return frame as Record<string, unknown>[];
  if (
    frame !== null &&
    typeof frame === 'object' &&
    Array.isArray((frame as Record<string, unknown>).records)
  ) {
    return (frame as { records: Record<string, unknown>[] }).records;
  }
  return null;
}

/**
 * Type guard: a value is the final report output iff it is a plain object that
 * carries a `frame` (a records ARRAY, or an empty-frame ENVELOPE — see
 * {@link frameRows}) together with a `columns` ARRAY. This distinguishes a
 * serialized `ReportArtifact` from the other output values (bare arrays of row
 * records, or a top-level frame-envelope which has NO `frame` field of its own).
 */
function isReportOutput(value: unknown): boolean {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) return false;
  const v = value as Record<string, unknown>;
  return frameRows(v.frame) !== null && Array.isArray(v.columns);
}

/**
 * Walk the nested `outputs` map (`{ step_id: { output_name: value } }`) and
 * return every report-shaped value in traversal order. We scan every step →
 * every named output so parallel report operations are not discarded.
 */
function findReportOutputs(outputs: Record<string, unknown> | null | undefined): ReportOutput[] {
  if (!outputs || typeof outputs !== 'object') return [];
  // Normalize a detected report so `frame` is ALWAYS a row array (resolving an
  // empty-frame envelope to its records) — the render path below then treats
  // `frame` uniformly without re-checking the wire shape.
  const normalize = (value: unknown): ReportOutput | null => {
    if (!isReportOutput(value)) return null;
    const v = value as Record<string, unknown>;
    return { ...(v as Record<string, unknown>), frame: frameRows(v.frame) ?? [] } as ReportOutput;
  };
  const reports: ReportOutput[] = [];
  for (const stepOutputs of Object.values(outputs)) {
    // A direct value already shaped as a report (defensive: tolerate a flat map).
    const direct = normalize(stepOutputs);
    if (direct) {
      reports.push(direct);
      continue;
    }
    if (stepOutputs && typeof stepOutputs === 'object' && !Array.isArray(stepOutputs)) {
      for (const value of Object.values(stepOutputs as Record<string, unknown>)) {
        const nested = normalize(value);
        if (nested) reports.push(nested);
      }
    }
  }
  return reports;
}

function inlineDeliverables(reports: ReportOutput[]): ReportDeliverable[] {
  return reports.flatMap((report) =>
    Array.isArray(report.deliverables)
      ? report.deliverables.filter(
          (delivery) => delivery?.channel === 'inline' && typeof delivery.text === 'string',
        )
      : [],
  );
}

/** Render any cell value as readable text without throwing on nested objects. */
function cellText(value: unknown): string {
  if (value === null || value === undefined) return '';
  if (typeof value === 'object') {
    try {
      return JSON.stringify(value);
    } catch {
      return String(value);
    }
  }
  return String(value);
}

export function FinalReportSection({ outputs }: FinalReportSectionProps) {
  const intl = useIntl();
  const reports = useMemo(() => findReportOutputs(outputs), [outputs]);
  const report = reports[0] ?? null;
  const inline = useMemo(() => inlineDeliverables(reports), [reports]);

  // No report-shaped output → render nothing (per spec).
  if (!report) return null;

  const columns = report.columns;
  const rows = report.frame;
  const totalRows = report.row_count ?? rows.length;
  const visibleRows = rows.slice(0, MAX_ROWS);
  const truncated = rows.length > MAX_ROWS || totalRows > visibleRows.length;

  return (
    <Card className="shadow-1 border-line-soft" data-testid="run-result-section">
      <CardHeader className="pb-2">
        <CardTitle className="text-[16px] leading-[1.4] font-semibold">
          {intl.formatMessage({ id: 'run.result', defaultMessage: 'Kết quả' })}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        {/* File + row-count metadata. */}
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px] leading-[1.5] text-muted-foreground">
          {report.filename && (
            <span className="inline-flex items-center gap-1.5">
              <span className="text-muted-foreground">
                {intl.formatMessage({ id: 'run.result.file', defaultMessage: 'Tệp' })}:
              </span>
              <span className="font-mono text-ink" data-testid="run-result-filename">
                {report.filename}
              </span>
            </span>
          )}
          <span data-testid="run-result-row-count">
            {intl.formatMessage(
              { id: 'run.result.rowCount', defaultMessage: '{count} dòng' },
              { count: totalRows },
            )}
          </span>
        </div>

        {columns.length === 0 || visibleRows.length === 0 ? (
          <p className="text-[13px] leading-[1.5] text-muted-foreground">
            {intl.formatMessage({ id: 'run.result.empty', defaultMessage: 'Báo cáo không có dòng dữ liệu nào.' })}
          </p>
        ) : (
          <div className="rounded-md border border-line-soft overflow-hidden">
            <Table data-testid="run-result-table">
              <TableHeader>
                <TableRow>
                  {columns.map((col) => (
                    <TableHead key={col} scope="col" className="h-9 px-3 text-[12px]">
                      {col}
                    </TableHead>
                  ))}
                </TableRow>
              </TableHeader>
              <TableBody>
                {visibleRows.map((row, rowIdx) => (
                  // Row records carry no stable id; index is a safe key for a
                  // read-only, non-reordered slice.
                  <TableRow key={rowIdx}>
                    {columns.map((col) => (
                      <TableCell
                        key={col}
                        className="px-3 py-2 text-[13px] align-top text-ink"
                      >
                        {cellText(row[col])}
                      </TableCell>
                    ))}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )}

        {truncated && (
          <p className="text-[12px] leading-[1.5] text-muted-foreground" data-testid="run-result-truncated">
            {intl.formatMessage(
              { id: 'run.result.shownNote', defaultMessage: 'Hiển thị {shown}/{total} dòng' },
              { shown: visibleRows.length, total: totalRows },
            )}
          </p>
        )}

        {inline.length > 0 && (
          <div className="space-y-3" data-testid="run-result-inline-deliverables">
            {inline.map((delivery, index) => (
              <section
                key={`${delivery.format ?? 'text'}-${index}`}
                className="rounded-md border border-line-soft bg-muted/20 p-3"
                data-testid="run-result-inline-deliverable"
              >
                {delivery.format && (
                  <p className="mb-2 text-[12px] font-medium uppercase tracking-wide text-muted-foreground">
                    {delivery.format}
                  </p>
                )}
                <pre className="whitespace-pre-wrap break-words font-sans text-[13px] leading-[1.6] text-ink">
                  {delivery.text}
                </pre>
              </section>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
