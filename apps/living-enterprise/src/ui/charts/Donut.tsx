/**
 * Donut — part-to-whole at a glance with a centre hero number. Named slices stop at the validated
 * series slots (the rest fold into "Other"), 2 px surface gaps between slices, legend always (≥ 2 series), per-slice tooltip with
 * value + share, hovered slice lifts outward. Colours: fixed series slots unless the caller
 * passes status colours for status semantics.
 */
import { useState, type ReactNode } from "react";
import { t } from "@/i18n";
import { ChartFrame, type LegendItem } from "./ChartFrame";
import { CHART, INK, SERIES_SLOTS, series as seriesColor } from "./messages";
import { arcPath } from "./scale";
import { useTooltip } from "./useTooltip";

export interface DonutSlice { id: string; label: string; value: number; color?: string }

export interface DonutProps {
  slices: DonutSlice[];
  format: (v: number) => string;
  hero: { value: string; label: string };
  size?: number;
  title?: ReactNode;
  subtitle?: ReactNode;
  provenance?: "simulated" | "measured" | "estimated";
  demo?: boolean;
  testId?: string;
  onSelect?: (sliceId: string) => void;
}

const GAP_DEG = 1.6;
const MIN_ARC_DEG = 1.5;
/** Identical arc endpoints draw nothing in SVG, so a lone slice stops just short of a full turn. */
const MAX_ARC = Math.PI * 2 - 0.001;

/**
 * Colour follows the entity (its index in the caller's list), never its rank after filtering. Slices
 * past the validated slots fold into one neutral "Other"; a caller-supplied colour (status) is kept.
 */
export function foldSlices(slices: DonutSlice[], otherLabel: string): Required<DonutSlice>[] {
  const named: Required<DonutSlice>[] = [];
  let other = 0;
  slices.forEach((s, i) => {
    if (s.value <= 0) return;
    if (s.color) named.push({ ...s, color: s.color });
    else if (i < SERIES_SLOTS) named.push({ ...s, color: seriesColor(i + 1) });
    else other += s.value;
  });
  if (other > 0) named.push({ id: "__other", label: otherLabel, value: other, color: INK.deemphasis });
  return named;
}

export function Donut(p: DonutProps) {
  const { format, hero, onSelect } = p;
  const tt = useTooltip();
  const [hover, setHover] = useState<string | null>(null);
  const slices = foldSlices(p.slices, t(CHART.other));
  const total = slices.reduce((a, s) => a + s.value, 0);
  const empty = total <= 0;
  const colored = slices;
  const legend: LegendItem[] = colored.map((s) => ({ label: s.label, color: s.color, shape: "rect" }));
  const table = {
    caption: typeof p.title === "string" ? p.title : t(CHART.share),
    columns: [t(CHART.category), t(CHART.value), t(CHART.share)],
    rows: p.slices.map((s) => [s.label, format(s.value), total > 0 ? `${(s.value / total * 100).toFixed(1)}%` : "0%"]),
  };
  const size = p.size ?? 168;
  const cx = size / 2;
  const cy = size / 2;
  const rOuter = size / 2 - 6;
  const rInner = rOuter - 22;
  const gap = (GAP_DEG * Math.PI) / 180;
  const minArc = (MIN_ARC_DEG * Math.PI) / 180;
  let angle = 0;

  return (
    <ChartFrame title={p.title} subtitle={p.subtitle} legend={legend} legendMin={1} provenance={p.provenance} demo={p.demo} table={table} tooltip={tt.tip} empty={empty} testId={p.testId}>
      {() => (
        <div className="flex justify-center">
          <svg viewBox={`0 0 ${size} ${size}`} width={size} height={size} role="group" aria-label={table.caption} className="block overflow-visible">
            {colored.map((s) => {
              const span = (s.value / total) * Math.PI * 2;
              const mid = angle + span / 2;
              const arc = Math.min(MAX_ARC, Math.max(span - (slices.length > 1 ? gap : 0), minArc));
              const a0 = mid - arc / 2;
              const a1 = mid + arc / 2;
              angle += span;
              const lift = hover === s.id ? 3 : 0;
              const rows = [{ key: s.id, label: s.label, value: format(s.value), color: s.color, shape: "rect" as const }, { key: "share", label: t(CHART.share), value: `${(s.value / total * 100).toFixed(1)}%` }];
              return (
                <path key={s.id} d={arcPath(cx, cy, rOuter + lift, rInner, a0, a1)} fill={s.color} role="button" tabIndex={0}
                  aria-label={`${s.label}: ${format(s.value)}`} style={{ cursor: onSelect ? "pointer" : "default", transition: "d 120ms" }}
                  onPointerMove={(e) => { setHover(s.id); tt.show(e, { rows }); }}
                  onPointerLeave={() => { setHover(null); tt.hide(); }}
                  onFocus={(e) => { setHover(s.id); tt.showAt(e.currentTarget, { rows }); }}
                  onBlur={() => { setHover(null); tt.hide(); }}
                  onClick={() => onSelect?.(s.id)}
                  onKeyDown={(e) => { if (onSelect && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); onSelect(s.id); } }} />
              );
            })}
            {/* Hero figure: proportional figures, same sans as the UI (never a display face). */}
            <text x={cx} y={cy - 2} textAnchor="middle" fontSize={22} fontWeight={600} fill="var(--color-ink)">{hero.value}</text>
            <text x={cx} y={cy + 14} textAnchor="middle" fontSize={10} fill={INK.muted}>{hero.label}</text>
          </svg>
        </div>
      )}
    </ChartFrame>
  );
}
