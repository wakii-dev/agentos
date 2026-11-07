/**
 * Stacked horizontal bar — part-to-whole per category (choosing-a-form.md). Segments are
 * separated by a 2 px surface gap (never a stroke), colours follow the series order in fixed
 * slots, totals are labelled selectively, the tooltip lists every segment at that category.
 */
import { useState, type ReactNode } from "react";
import { t } from "@/i18n";
import { ChartFrame, type LegendItem } from "./ChartFrame";
import { CHART, INK, series as seriesColor } from "./messages";
import { barPath, charsFor, ellipsize, labelWidth, linearScale, maxOf, niceTicks, stackTotals } from "./scale";
import { useTooltip, type TooltipRow } from "./useTooltip";

export interface StackSeries { id: string; label: string; color?: string; values: number[] }

export interface StackedBarProps {
  categories: string[];
  series: StackSeries[];
  format: (v: number) => string;
  labels?: "max" | "all" | "none";
  onSelect?: (categoryIndex: number) => void;
  title?: ReactNode;
  subtitle?: ReactNode;
  provenance?: "simulated" | "measured" | "estimated";
  demo?: boolean;
  testId?: string;
}

const ROW_H = 26;
const BAR_H = 16;
const GAP = 2;

export function StackedBar(p: StackedBarProps) {
  const { categories, series, format, labels = "max", onSelect } = p;
  const tt = useTooltip();
  const [hover, setHover] = useState<number | null>(null);
  const colors = series.map((s, i) => s.color ?? seriesColor(i + 1));
  const totals = stackTotals(series.map((s) => s.values), categories.length);
  const vmax = maxOf(totals);
  const empty = categories.length === 0 || vmax <= 0;
  const ticks = niceTicks(0, vmax, 3);
  // Every total labelled ⇒ no axis numbers: one figure, one format.
  const showTicks = labels !== "all";
  const domainMax = ticks[ticks.length - 1] || 1;
  const maxIndex = totals.indexOf(vmax);
  const legend: LegendItem[] = series.map((s, i) => ({ label: s.label, color: colors[i], shape: "rect" }));
  const table = {
    caption: typeof p.title === "string" ? p.title : t(CHART.value),
    columns: [t(CHART.category), ...series.map((s) => s.label), t(CHART.total)],
    rows: categories.map((c, i) => [c, ...series.map((s) => format(s.values[i] ?? 0)), format(totals[i])]),
  };
  const rowsFor = (ci: number): TooltipRow[] => [
    ...series.map((s, si) => ({ key: s.id, label: s.label, value: format(s.values[ci] ?? 0), color: colors[si], shape: "rect" as const })),
    { key: "__total", label: t(CHART.total), value: format(totals[ci]) },
  ];

  return (
    <ChartFrame title={p.title} subtitle={p.subtitle} legend={legend} provenance={p.provenance} demo={p.demo} table={table} tooltip={tt.tip} empty={empty} testId={p.testId}>
      {(width) => {
        const labelW = labelWidth(categories, width);
        const valueW = 52;
        const x0 = labelW + 8;
        const x1 = Math.max(x0 + 40, width - valueW);
        const x = linearScale([0, domainMax], [x0, x1]);
        const n = categories.length;
        const height = n * ROW_H + (showTicks ? 18 : 10);
        return (
          <svg viewBox={`0 0 ${width} ${height}`} width="100%" height={height} role="group" aria-label={table.caption} className="block overflow-visible">
            {ticks.map((tk) => <line key={tk} x1={x(tk)} x2={x(tk)} y1={0} y2={n * ROW_H} stroke={tk === 0 ? INK.axis : INK.grid} strokeWidth={1} />)}
            {showTicks && ticks.filter((tk) => tk > 0).map((tk) => <text key={`t${tk}`} x={x(tk)} y={n * ROW_H + 13} textAnchor="middle" fontSize={10} fill={INK.muted}>{format(tk)}</text>)}
            {categories.map((c, ci) => {
              const y = ci * ROW_H + (ROW_H - BAR_H) / 2;
              let cursor = 0;
              return (
                <g key={c} style={{ opacity: hover === null || hover === ci ? 1 : 0.8 }}>
                  <text x={labelW} y={ci * ROW_H + ROW_H / 2 + 3.5} textAnchor="end" fontSize={11} fill={INK.text}>{ellipsize(c, charsFor(labelW, 11))}</text>
                  {/* Rounded clip for the whole stack: 4 px data-end, square baseline. */}
                  {series.map((s, si) => {
                    const v = s.values[ci] ?? 0;
                    const sx = x(cursor);
                    cursor += v;
                    const ex = x(cursor);
                    const w = Math.max(0, ex - sx - (si < series.length - 1 && v > 0 ? GAP : 0));
                    if (w <= 0) return null;
                    const last = si === series.length - 1 || series.slice(si + 1).every((r) => (r.values[ci] ?? 0) <= 0);
                    const style = { filter: hover === ci ? "brightness(1.18)" : undefined };
                    return last
                      ? <path key={s.id} d={barPath(sx, y, w, BAR_H, "right")} fill={colors[si]} style={style} />
                      : <rect key={s.id} x={sx} y={y} width={w} height={BAR_H} fill={colors[si]} style={style} />;
                  })}
                  {(labels === "all" || (labels === "max" && ci === maxIndex)) && totals[ci] > 0 && (
                    <text x={x(totals[ci]) + 6} y={y + BAR_H / 2 + 3.5} fontSize={10} fill={INK.text} className="tabular-nums">{format(totals[ci])}</text>
                  )}
                  <rect x={0} y={ci * ROW_H} width={width} height={ROW_H} fill="transparent" role="button" tabIndex={0}
                    aria-label={`${c}: ${format(totals[ci])}`} style={{ cursor: onSelect ? "pointer" : "default" }}
                    onPointerMove={(e) => { setHover(ci); tt.show(e, { title: c, rows: rowsFor(ci) }); }}
                    onPointerLeave={() => { setHover(null); tt.hide(); }}
                    onFocus={(e) => { setHover(ci); tt.showAt(e.currentTarget, { title: c, rows: rowsFor(ci) }); }}
                    onBlur={() => { setHover(null); tt.hide(); }}
                    onClick={() => onSelect?.(ci)}
                    onKeyDown={(e) => { if (onSelect && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); onSelect(ci); } }} />
                </g>
              );
            })}
          </svg>
        );
      }}
    </ChartFrame>
  );
}
