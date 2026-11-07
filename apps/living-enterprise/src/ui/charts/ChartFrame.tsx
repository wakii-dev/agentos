/**
 * Chart container (components.md Tier 0): title, legend (≥ 2 series), provenance tag, the
 * table-view toggle (accessibility twin of every chart) and the tooltip portal. Children render
 * the SVG with the measured width so `viewBox` scales with the 400 px column.
 */
import { useState, type ReactNode } from "react";
import { ChartColumn, Table } from "lucide-react";
import clsx from "clsx";
import { t } from "@/i18n";
import { DemoBadge, IconButton, Provenance } from "@/ui/common";
import { CHART } from "./messages";
import { useMeasuredWidth, type TooltipState } from "./useTooltip";
import { TooltipPortal } from "./TooltipPortal";

export interface LegendItem { label: string; color: string; shape?: "rect" | "line" }

export interface TableSpec {
  caption: string;
  columns: string[];
  rows: (string | number)[][];
}

export interface ChartFrameProps {
  title?: ReactNode;
  subtitle?: ReactNode;
  legend?: LegendItem[];
  /** Fewest items that earn a legend (default 2). A lone donut slice has no other name. */
  legendMin?: number;
  provenance?: "simulated" | "measured" | "estimated";
  demo?: boolean;
  table: TableSpec;
  tooltip: TooltipState | null;
  /** Rendered when there is nothing to plot (never an empty axis). */
  empty?: boolean;
  testId?: string;
  className?: string;
  children: (width: number) => ReactNode;
}

export function ChartFrame({ title, subtitle, legend, legendMin = 2, provenance, demo, table, tooltip, empty, testId, className, children }: ChartFrameProps) {
  const [showTable, setShowTable] = useState(false);
  const [ref, width] = useMeasuredWidth<HTMLDivElement>();
  const showLegend = !!legend && legend.length >= legendMin && !showTable;
  return (
    <figure data-testid={testId} className={clsx("m-0 min-w-0", className)}>
      {(title || provenance || demo) && (
        <figcaption className="mb-2 flex items-start justify-between gap-2">
          <div className="min-w-0">
            {title && <div className="text-[13px] font-semibold leading-snug text-balance text-ink">{title}</div>}
            {subtitle && <div className="mt-0.5 text-[11px] text-muted">{subtitle}</div>}
          </div>
          <div className="flex shrink-0 items-center gap-1">
            {demo && <DemoBadge />}
            {provenance && <Provenance kind={provenance} />}
            <IconButton label={t(showTable ? CHART.chartView : CHART.tableView)} aria-pressed={showTable} onClick={() => setShowTable((v) => !v)}>
              {showTable ? <ChartColumn size={16} aria-hidden /> : <Table size={16} aria-hidden />}
            </IconButton>
          </div>
        </figcaption>
      )}
      {showLegend && (
        <ul aria-label={t(CHART.legend)} className="mb-1.5 flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-ink-2">
          {legend.map((it) => (
            <li key={it.label} className="flex min-w-0 items-start gap-1.5">
              <span aria-hidden className={it.shape === "line" ? "mt-1.5 h-0.5 w-3.5 shrink-0 rounded-full" : "mt-0.5 h-2.5 w-2.5 shrink-0 rounded-[3px]"} style={{ background: it.color }} />
              <span className="min-w-0 leading-snug">{it.label}</span>
            </li>
          ))}
        </ul>
      )}
      <div ref={ref} className="min-w-0">
        {showTable ? <DataTable spec={table} /> : empty ? <EmptyState /> : children(width)}
      </div>
      {tooltip && !showTable && <TooltipPortal tip={tooltip} />}
    </figure>
  );
}

function EmptyState() {
  return <div className="rounded-xl border border-dashed border-line px-3 py-6 text-center text-xs text-muted">{t(CHART.noData)}</div>;
}

/** The WCAG-clean twin: same numbers, plain table, tabular figures in columns. */
export function DataTable({ spec }: { spec: TableSpec }) {
  return (
    <div className="scroll-thin max-h-72 overflow-auto rounded-xl border border-line-soft">
      <table className="w-full border-collapse text-xs">
        <caption className="sr-only">{spec.caption}</caption>
        <thead className="sticky top-0 bg-card-solid text-[11px] uppercase tracking-wide text-muted">
          <tr>{spec.columns.map((c, i) => <th key={c} scope="col" className={clsx("px-2 py-1.5 font-medium", i === 0 ? "text-left" : "text-right")}>{c}</th>)}</tr>
        </thead>
        <tbody>
          {spec.rows.map((r, ri) => (
            <tr key={ri} className="border-t border-line-soft">
              {r.map((cell, ci) => (
                ci === 0
                  ? <th key={ci} scope="row" className="px-2 py-1.5 text-left font-normal text-ink-2">{cell}</th>
                  : <td key={ci} className="px-2 py-1.5 text-right tabular-nums text-ink">{cell}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
