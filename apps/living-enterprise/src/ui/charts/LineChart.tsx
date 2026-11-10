/**
 * Multi-series line chart on ONE y axis (never dual axis — index to a common base instead).
 * 2 px round-joined lines, ≥ 8 px markers with a 2 px surface ring at the crosshair, a vertical
 * hairline that snaps to the nearest X, one tooltip listing every series, selective end labels
 * (≤ 3 series), a 10 % area wash for a single series, solid hairline grid.
 */
import { useState, type ReactNode } from "react";
import { t } from "@/i18n";
import { ChartFrame, type LegendItem } from "./ChartFrame";
import { CHART, INK, series as seriesColor } from "./messages";
import { linearScale, maxOf, nearestIndex, niceTicks } from "./scale";
import { useTooltip } from "./useTooltip";

export interface LineSeries { id: string; label: string; color?: string; values: number[] }

export interface LineChartProps {
  /** Evenly spaced x positions (days, weeks, events). */
  xLabels: string[];
  series: LineSeries[];
  format: (v: number) => string;
  height?: number;
  title?: ReactNode;
  subtitle?: ReactNode;
  provenance?: "simulated" | "measured" | "estimated";
  demo?: boolean;
  testId?: string;
}

export function LineChart(p: LineChartProps) {
  const { xLabels, series, format } = p;
  const tt = useTooltip();
  const [cursor, setCursor] = useState<number | null>(null);
  const colors = series.map((s, i) => s.color ?? seriesColor(i + 1));
  const vmax = maxOf(series.flatMap((s) => s.values));
  const n = xLabels.length;
  const empty = n < 2 || vmax <= 0;
  const ticks = niceTicks(0, vmax, 4);
  const domainMax = ticks[ticks.length - 1] || 1;
  const legend: LegendItem[] = series.map((s, i) => ({ label: s.label, color: colors[i], shape: "line" }));
  const table = {
    caption: typeof p.title === "string" ? p.title : t(CHART.value),
    columns: [t(CHART.point), ...series.map((s) => s.label)],
    rows: xLabels.map((l, i) => [l, ...series.map((s) => format(s.values[i] ?? 0))]),
  };
  const height = p.height ?? 160;
  const axisW = 36;
  const top = 10;
  const bottom = 18;

  return (
    <ChartFrame title={p.title} subtitle={p.subtitle} legend={legend} provenance={p.provenance} demo={p.demo} table={table} tooltip={tt.tip} empty={empty} testId={p.testId}>
      {(width) => {
        const endLabelW = series.length <= 3 ? 44 : 8;
        const x = linearScale([0, Math.max(1, n - 1)], [axisW, width - endLabelW]);
        const y = linearScale([0, domainMax], [height - bottom, top]);
        const xs = xLabels.map((_, i) => x(i));
        const xTickEvery = Math.max(1, Math.ceil(n / 4));
        const path = (vals: number[]) => vals.map((v, i) => `${i === 0 ? "M" : "L"}${x(i)},${y(v)}`).join(" ");
        const readout = (i: number) => ({
          title: xLabels[i],
          rows: series.map((s, si) => ({ key: s.id, label: s.label, value: format(s.values[i] ?? 0), color: colors[si], shape: "line" as const })),
        });
        return (
          <svg viewBox={`0 0 ${width} ${height}`} width="100%" height={height} role="group" aria-label={table.caption} className="block overflow-visible"
            onPointerMove={(e) => {
              const rect = e.currentTarget.getBoundingClientRect();
              const px = ((e.clientX - rect.left) / rect.width) * width;
              const i = nearestIndex(xs, px);
              if (i >= 0) { setCursor(i); tt.show(e, readout(i)); }
            }}
            onPointerLeave={() => { setCursor(null); tt.hide(); }}>
            {ticks.map((tk) => (
              <g key={tk}>
                <line x1={axisW} x2={width - endLabelW} y1={y(tk)} y2={y(tk)} stroke={tk === 0 ? INK.axis : INK.grid} strokeWidth={1} />
                <text x={axisW - 6} y={y(tk) + 3.5} textAnchor="end" fontSize={10} fill={INK.muted}>{format(tk)}</text>
              </g>
            ))}
            {xLabels.map((l, i) => (i % xTickEvery === 0 || i === n - 1) && (
              <text key={l + i} x={x(i)} y={height - 5} textAnchor={i === n - 1 ? "end" : i === 0 ? "start" : "middle"} fontSize={10} fill={INK.muted}>{l}</text>
            ))}
            {series.length === 1 && (
              <path d={`${path(series[0].values)} L${x(n - 1)},${y(0)} L${x(0)},${y(0)} Z`} fill={colors[0]} opacity={0.1} />
            )}
            {series.map((s, si) => (
              <g key={s.id}>
                <path d={path(s.values)} fill="none" stroke={colors[si]} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
                {series.length <= 3 && (
                  <text x={x(n - 1) + 6} y={y(s.values[n - 1] ?? 0) + 3.5} fontSize={10} fill={INK.text} className="tabular-nums">{format(s.values[n - 1] ?? 0)}</text>
                )}
              </g>
            ))}
            {cursor !== null && (
              <g>
                <line x1={x(cursor)} x2={x(cursor)} y1={top} y2={height - bottom} stroke={INK.axis} strokeWidth={1} />
                {series.map((s, si) => (
                  <circle key={s.id} cx={x(cursor)} cy={y(s.values[cursor] ?? 0)} r={4} fill={colors[si]} stroke={INK.surface} strokeWidth={2} />
                ))}
              </g>
            )}
            {/* Keyboard twin: focusable points at a 24 px pitch minimum (hit area ≥ the dot). */}
            {xs.map((px, i) => (
              <rect key={i} x={px - Math.max(12, (width - axisW) / n / 2)} y={top} width={Math.max(24, (width - axisW) / n)} height={height - top - bottom} fill="transparent" role="img" tabIndex={0}
                aria-label={`${xLabels[i]}: ${series.map((s) => `${s.label} ${format(s.values[i] ?? 0)}`).join(", ")}`}
                onFocus={(e) => { setCursor(i); tt.showAt(e.currentTarget, readout(i)); }}
                onBlur={() => { setCursor(null); tt.hide(); }} />
            ))}
          </svg>
        );
      }}
    </ChartFrame>
  );
}
