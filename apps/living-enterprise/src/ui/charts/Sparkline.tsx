/**
 * Sparkline (stat-tile trend contract): a 2 px line in the de-emphasis hue with the current
 * point in the accent, ≥ 8 px end marker with a surface ring, optional 10 % wash, crosshair
 * tooltip. Bare SVG — hosts wrap it in a ChartFrame or a table that already shows the numbers.
 */
import { useState } from "react";
import { INK } from "./messages";
import { linearScale, maxOf, nearestIndex } from "./scale";
import { useTooltip, type TooltipApi } from "./useTooltip";
import { TooltipPortal } from "./TooltipPortal";

export interface SparklineProps {
  values: number[];
  labels?: string[];
  format?: (v: number) => string;
  width?: number;
  height?: number;
  tone?: "muted" | "accent";
  area?: boolean;
  /** Accessible description of what the trend is. */
  label: string;
  /** Share the host chart's tooltip instead of rendering an own portal. */
  tooltipApi?: TooltipApi;
}

export function Sparkline({ values, labels, format = String, width = 96, height = 26, tone = "muted", area = false, label, tooltipApi }: SparklineProps) {
  const own = useTooltip();
  const tt = tooltipApi ?? own;
  const [cursor, setCursor] = useState<number | null>(null);
  const n = values.length;
  const vmax = maxOf(values) || 1;
  const x = linearScale([0, Math.max(1, n - 1)], [4, width - 6]);
  const y = linearScale([0, vmax], [height - 5, 5]);
  const xs = values.map((_, i) => x(i));
  const stroke = tone === "accent" ? INK.accent : INK.muted;
  const d = values.map((v, i) => `${i === 0 ? "M" : "L"}${x(i)},${y(v)}`).join(" ");
  const last = n - 1;
  const show = (e: { clientX: number; clientY: number }, i: number) => {
    setCursor(i);
    tt.show(e, { title: labels?.[i], rows: [{ key: "v", label, value: format(values[i] ?? 0), color: stroke, shape: "line" }] });
  };
  if (n === 0) return null;
  return (
    <>
      <svg viewBox={`0 0 ${width} ${height}`} width={width} height={height} role="img" aria-label={`${label}: ${format(values[last] ?? 0)}`} className="block overflow-visible"
        onPointerMove={(e) => { const r = e.currentTarget.getBoundingClientRect(); const i = nearestIndex(xs, ((e.clientX - r.left) / r.width) * width); if (i >= 0) show(e, i); }}
        onPointerLeave={() => { setCursor(null); tt.hide(); }}
        tabIndex={0}
        onFocus={(e) => { setCursor(last); tt.showAt(e.currentTarget, { title: labels?.[last], rows: [{ key: "v", label, value: format(values[last] ?? 0), color: stroke, shape: "line" }] }); }}
        onBlur={() => { setCursor(null); tt.hide(); }}>
        {area && n > 1 && <path d={`${d} L${x(last)},${y(0)} L${x(0)},${y(0)} Z`} fill={stroke} opacity={0.1} />}
        {n > 1 && <path d={d} fill="none" stroke={stroke} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />}
        {cursor !== null && cursor !== last && <line x1={x(cursor)} x2={x(cursor)} y1={3} y2={height - 3} stroke={INK.axis} strokeWidth={1} />}
        {cursor !== null && cursor !== last && <circle cx={x(cursor)} cy={y(values[cursor])} r={4} fill={stroke} stroke={INK.surface} strokeWidth={2} />}
        <circle cx={x(last)} cy={y(values[last])} r={4} fill={INK.accent} stroke={INK.surface} strokeWidth={2} />
      </svg>
      {!tooltipApi && own.tip && <TooltipPortal tip={own.tip} />}
    </>
  );
}
