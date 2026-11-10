/**
 * Bar chart — horizontal (default; long category names) or vertical, single or grouped series.
 * Marks per marks-and-anatomy.md: ≤ 24 px thick, 4 px rounded data-end, square baseline, 2 px
 * surface gap between grouped neighbours, selective direct labels (max by default), recessive
 * solid hairline grid. One series ⇒ one colour (slot 1) — never a value ramp on nominal
 * categories; `emphasis` greys the rest for the "one entity matters" story.
 */
import { useState, type ReactNode } from "react";
import { t } from "@/i18n";
import { ChartFrame, type LegendItem } from "./ChartFrame";
import { CHART, INK, series as seriesColor } from "./messages";
import { barPath, charsFor, ellipsize, labelWidth, linearScale, maxOf, niceTicks } from "./scale";
import { useTooltip, type TooltipRow } from "./useTooltip";

export interface BarSeries { id: string; label: string; color?: string; values: number[] }

export interface BarChartProps {
  categories: string[];
  series: BarSeries[];
  orientation?: "horizontal" | "vertical";
  format: (v: number) => string;
  /** Direct labels: the extreme only (default), every bar, or none. */
  labels?: "max" | "all" | "none";
  /** Category index to emphasise (others de-emphasised). Single-series only. */
  emphasis?: number | null;
  onSelect?: (categoryIndex: number) => void;
  title?: ReactNode;
  subtitle?: ReactNode;
  provenance?: "simulated" | "measured" | "estimated";
  demo?: boolean;
  height?: number;
  testId?: string;
}

const ROW_H = 26;
const BAR_MAX = 18;
const GAP = 2;

export function BarChart(p: BarChartProps) {
  const { categories, series, format, labels = "max", emphasis = null, onSelect } = p;
  const tt = useTooltip();
  const [hover, setHover] = useState<number | null>(null);
  const colors = series.map((s, i) => s.color ?? seriesColor(i + 1));
  const allValues = series.flatMap((s) => s.values);
  const vmax = maxOf(allValues);
  const empty = categories.length === 0 || vmax <= 0;
  const legend: LegendItem[] = series.map((s, i) => ({ label: s.label, color: colors[i], shape: "rect" }));
  const table = {
    caption: typeof p.title === "string" ? p.title : t(CHART.value),
    columns: [t(CHART.category), ...series.map((s) => s.label)],
    rows: categories.map((c, i) => [c, ...series.map((s) => format(s.values[i] ?? 0))]),
  };
  const maxIndex = (() => { let bi = -1; let bv = -Infinity; allValues.forEach((v, i) => { if (v > bv) { bv = v; bi = i % Math.max(1, categories.length); } }); return bi; })();
  const rowsFor = (ci: number): TooltipRow[] => series.map((s, si) => ({ key: s.id, label: s.label, value: format(s.values[ci] ?? 0), color: colors[si], shape: "rect" }));
  const ticks = niceTicks(0, vmax, 3);
  const domainMax = ticks[ticks.length - 1] || 1;

  const hit = (ci: number, x: number, y: number, w: number, h: number) => (
    <rect
      key={`hit-${ci}`} x={x} y={y} width={w} height={h} fill="transparent" role="button" tabIndex={0}
      aria-label={`${categories[ci]}: ${series.map((s) => `${s.label} ${format(s.values[ci] ?? 0)}`).join(", ")}`}
      style={{ cursor: onSelect ? "pointer" : "default" }}
      onPointerMove={(e) => { setHover(ci); tt.show(e, { title: categories[ci], rows: rowsFor(ci) }); }}
      onPointerLeave={() => { setHover(null); tt.hide(); }}
      onFocus={(e) => { setHover(ci); tt.showAt(e.currentTarget, { title: categories[ci], rows: rowsFor(ci) }); }}
      onBlur={() => { setHover(null); tt.hide(); }}
      onClick={() => onSelect?.(ci)}
      onKeyDown={(e) => { if (onSelect && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); onSelect(ci); } }}
    />
  );
  const fillFor = (ci: number, si: number) => (emphasis !== null && series.length === 1 && ci !== emphasis ? INK.deemphasis : colors[si]);
  const showLabel = (ci: number) => labels === "all" || (labels === "max" && ci === maxIndex);

  return (
    <ChartFrame title={p.title} subtitle={p.subtitle} legend={legend} provenance={p.provenance} demo={p.demo} table={table} tooltip={tt.tip} empty={empty} testId={p.testId}>
      {(width) => p.orientation === "vertical"
        ? <Vertical {...{ showTicks: labels !== "all", zeroLabels: labels !== "none" && series.length === 1, label: table.caption, width, height: p.height ?? 170, categories, series, colors, format, domainMax, ticks, hover, hit, fillFor, showLabel }} />
        : <Horizontal {...{ showTicks: labels !== "all", zeroLabels: labels !== "none" && series.length === 1, label: table.caption, width, categories, series, colors, format, domainMax, ticks, hover, hit, fillFor, showLabel }} />}
    </ChartFrame>
  );
}

interface Inner {
  /** Every bar labelled ⇒ no axis numbers: one figure, one format. */
  showTicks: boolean;
  /** A zero bar paints nothing, so its value is the only mark: without it the row reads as missing data. */
  zeroLabels: boolean;
  label: string; width: number; categories: string[]; series: BarSeries[]; colors: string[]; format: (v: number) => string;
  domainMax: number; ticks: number[]; hover: number | null;
  hit: (ci: number, x: number, y: number, w: number, h: number) => ReactNode;
  fillFor: (ci: number, si: number) => string; showLabel: (ci: number) => boolean;
}

function Horizontal({ showTicks, zeroLabels, label, width, categories, series, format, domainMax, ticks, hover, hit, fillFor, showLabel }: Inner) {
  const labelW = labelWidth(categories, width);
  const valueW = 52;
  const x0 = labelW + 8;
  const x1 = Math.max(x0 + 40, width - valueW);
  const x = linearScale([0, domainMax], [x0, x1]);
  const n = categories.length;
  const barH = Math.min(BAR_MAX, Math.floor((ROW_H - 6 - GAP * (series.length - 1)) / series.length));
  const groupH = barH * series.length + GAP * (series.length - 1);
  const height = n * ROW_H + (showTicks ? 18 : 10);
  return (
    <svg viewBox={`0 0 ${width} ${height}`} width="100%" height={height} role="group" aria-label={label} className="block overflow-visible">
      {ticks.map((tk) => <line key={tk} x1={x(tk)} x2={x(tk)} y1={0} y2={n * ROW_H} stroke={tk === 0 ? INK.axis : INK.grid} strokeWidth={1} />)}
      {showTicks && ticks.filter((tk) => tk > 0).map((tk) => <text key={`t${tk}`} x={x(tk)} y={n * ROW_H + 13} textAnchor="middle" fontSize={10} fill={INK.muted}>{format(tk)}</text>)}
      {categories.map((c, ci) => {
        const yTop = ci * ROW_H + (ROW_H - groupH) / 2;
        return (
          <g key={c} style={{ opacity: hover === null || hover === ci ? 1 : 0.8 }}>
            <text x={labelW} y={ci * ROW_H + ROW_H / 2 + 3.5} textAnchor="end" fontSize={11} fill={INK.text}>
              {ellipsize(c, charsFor(labelW, 11))}
            </text>
            {series.map((s, si) => {
              const v = s.values[ci] ?? 0;
              const y = yTop + si * (barH + GAP);
              return (
                <g key={s.id}>
                  <path d={barPath(x0, y, x(v) - x0, barH, "right")} fill={fillFor(ci, si)} style={{ filter: hover === ci ? "brightness(1.18)" : undefined }} />
                  {showLabel(ci) && v > 0 && <text x={x(v) + 6} y={y + barH / 2 + 3.5} fontSize={10} fill={INK.text} className="tabular-nums">{format(v)}</text>}
                  {zeroLabels && v <= 0 && <text x={x0 + 6} y={y + barH / 2 + 3.5} fontSize={10} fill={INK.muted} className="tabular-nums">{format(0)}</text>}
                </g>
              );
            })}
            {hit(ci, 0, ci * ROW_H, width, ROW_H)}
          </g>
        );
      })}
    </svg>
  );
}

function Vertical({ showTicks, zeroLabels, label, width, height, categories, series, format, domainMax, ticks, hover, hit, fillFor, showLabel }: Inner & { height: number }) {
  const axisW = 34;
  const top = 14;
  const bottom = 18;
  const y = linearScale([0, domainMax], [height - bottom, top]);
  const n = Math.max(1, categories.length);
  const slot = (width - axisW) / n;
  const barW = Math.min(BAR_MAX, Math.floor((slot * 0.7 - GAP * (series.length - 1)) / series.length));
  const groupW = barW * series.length + GAP * (series.length - 1);
  return (
    <svg viewBox={`0 0 ${width} ${height}`} width="100%" height={height} role="group" aria-label={label} className="block overflow-visible">
      {ticks.map((tk) => (
        <g key={tk}>
          <line x1={axisW} x2={width} y1={y(tk)} y2={y(tk)} stroke={tk === 0 ? INK.axis : INK.grid} strokeWidth={1} />
          {showTicks && tk > 0 && <text x={axisW - 6} y={y(tk) + 3.5} textAnchor="end" fontSize={10} fill={INK.muted}>{format(tk)}</text>}
        </g>
      ))}
      {categories.map((c, ci) => {
        const gx = axisW + ci * slot + (slot - groupW) / 2;
        return (
          <g key={c}>
            {series.map((s, si) => {
              const v = s.values[ci] ?? 0;
              const bx = gx + si * (barW + GAP);
              return (
                <g key={s.id}>
                  <path d={barPath(bx, y(v), barW, y(0) - y(v), "up")} fill={fillFor(ci, si)} style={{ filter: hover === ci ? "brightness(1.18)" : undefined }} />
                  {showLabel(ci) && v > 0 && <text x={bx + barW / 2} y={y(v) - 4} textAnchor="middle" fontSize={10} fill={INK.text}>{format(v)}</text>}
                  {zeroLabels && v <= 0 && <text x={bx + barW / 2} y={y(0) - 4} textAnchor="middle" fontSize={10} fill={INK.muted}>{format(0)}</text>}
                </g>
              );
            })}
            <text x={axisW + ci * slot + slot / 2} y={height - 5} textAnchor="middle" fontSize={10} fill={INK.muted}>
              {ellipsize(c, charsFor(slot, 10))}
            </text>
            {hit(ci, axisW + ci * slot, 0, slot, height)}
          </g>
        );
      })}
    </svg>
  );
}
