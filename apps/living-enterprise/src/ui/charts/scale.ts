/**
 * Pure scale helpers for the SVG chart primitives (no DOM, fully tested in scale.test.ts).
 *
 * `niceTicks` follows the d3 "nice step" heuristic (1 / 2 / 5 × 10^k) so axis ticks always land
 * on round numbers; `linearScale` maps a domain onto a pixel range and can invert a pixel back
 * to a value (used by the line-chart crosshair to snap to the nearest X).
 */

export interface LinearScale {
  (value: number): number;
  invert(pixel: number): number;
  domain: readonly [number, number];
  range: readonly [number, number];
}

export function linearScale(domain: readonly [number, number], range: readonly [number, number]): LinearScale {
  const [d0, d1] = domain;
  const [r0, r1] = range;
  const span = d1 - d0;
  const fn = ((v: number) => (span === 0 ? r0 : r0 + ((v - d0) / span) * (r1 - r0))) as LinearScale;
  fn.invert = (p: number) => (r1 === r0 ? d0 : d0 + ((p - r0) / (r1 - r0)) * span);
  fn.domain = domain;
  fn.range = range;
  return fn;
}

/** Round step for ~`count` ticks across [min, max]: 1 / 2 / 5 × 10^k. */
export function tickStep(min: number, max: number, count = 5): number {
  const span = Math.abs(max - min);
  if (span === 0 || !Number.isFinite(span)) return 1;
  const raw = span / Math.max(1, count);
  const pow = Math.pow(10, Math.floor(Math.log10(raw)));
  const err = raw / pow;
  const factor = err >= Math.sqrt(50) ? 10 : err >= Math.sqrt(10) ? 5 : err >= Math.sqrt(2) ? 2 : 1;
  return factor * pow;
}

/** Ticks on round numbers covering [min, max]; always includes a tick ≤ min and ≥ max. */
export function niceTicks(min: number, max: number, count = 5): number[] {
  if (!Number.isFinite(min) || !Number.isFinite(max)) return [0];
  if (min === max) return [min];
  const lo = Math.min(min, max);
  const hi = Math.max(min, max);
  const step = tickStep(lo, hi, count);
  const start = Math.floor(lo / step) * step;
  const end = Math.ceil(hi / step) * step;
  const ticks: number[] = [];
  // Guard against float drift (0.1 + 0.2): round to the step's decimals.
  const decimals = Math.max(0, -Math.floor(Math.log10(step)) + 1);
  for (let v = start; v <= end + step / 2; v += step) ticks.push(Number(v.toFixed(decimals)));
  return ticks;
}

/** Domain extended to the nearest nice ticks (so bars never touch the frame edge). */
export function niceDomain(min: number, max: number, count = 5): [number, number] {
  const ticks = niceTicks(min, max, count);
  return [ticks[0], ticks[ticks.length - 1]];
}

/** Characters of `fontSize` px text that fit in `px` (average glyph ≈ 0.56 em; never below 4). */
export function charsFor(px: number, fontSize: number): number {
  return Math.max(4, Math.floor(px / (fontSize * 0.56)));
}

/** Category column width: as wide as the longest name needs, up to a share that still leaves room for the marks. */
export function labelWidth(categories: readonly string[], width: number, fontSize = 11): number {
  const longest = categories.reduce((m, c) => Math.max(m, c.length), 0);
  return Math.round(Math.min(width * 0.46, Math.max(64, longest * fontSize * 0.56 + 4)));
}

/** Clip SVG text that cannot wrap; the full text stays in the tooltip, aria-label and table twin. */
export function ellipsize(s: string, max: number): string {
  return s.length > max ? `${s.slice(0, Math.max(1, max - 1))}…` : s;
}

/** Largest value of a list of series (0 when empty) — the upper bound of a magnitude axis. */
export function maxOf(values: readonly number[]): number {
  let m = 0;
  for (const v of values) if (Number.isFinite(v) && v > m) m = v;
  return m;
}

/** Sum per index across series (for stacked totals). */
export function stackTotals(series: readonly (readonly number[])[], length: number): number[] {
  const out = new Array<number>(length).fill(0);
  for (const s of series) for (let i = 0; i < length; i++) out[i] += s[i] ?? 0;
  return out;
}

/** Index of the point whose x is nearest to `x` in a sorted array (binary search). */
export function nearestIndex(xs: readonly number[], x: number): number {
  if (xs.length === 0) return -1;
  let lo = 0;
  let hi = xs.length - 1;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (xs[mid] < x) lo = mid + 1; else hi = mid;
  }
  if (lo > 0 && Math.abs(xs[lo - 1] - x) <= Math.abs(xs[lo] - x)) return lo - 1;
  return lo;
}

/** SVG path for a bar with a 4 px rounded data-end and a square baseline (marks-and-anatomy). */
export function barPath(x: number, y: number, w: number, h: number, dir: "up" | "right", r = 4): string {
  if (w <= 0 || h <= 0) return "";
  const rr = Math.min(r, w / 2, h / 2);
  if (dir === "right") {
    // baseline at the left edge, rounded on the right
    return `M${x},${y} H${x + w - rr} Q${x + w},${y} ${x + w},${y + rr} V${y + h - rr} Q${x + w},${y + h} ${x + w - rr},${y + h} H${x} Z`;
  }
  // baseline at the bottom edge, rounded on the top
  return `M${x},${y + h} V${y + rr} Q${x},${y} ${x + rr},${y} H${x + w - rr} Q${x + w},${y} ${x + w},${y + rr} V${y + h} Z`;
}

/** Donut arc path between two angles (radians, 0 at 12 o'clock, clockwise). */
export function arcPath(cx: number, cy: number, rOuter: number, rInner: number, a0: number, a1: number): string {
  const p = (r: number, a: number): [number, number] => [cx + r * Math.sin(a), cy - r * Math.cos(a)];
  const large = a1 - a0 > Math.PI ? 1 : 0;
  const [x0, y0] = p(rOuter, a0);
  const [x1, y1] = p(rOuter, a1);
  const [x2, y2] = p(rInner, a1);
  const [x3, y3] = p(rInner, a0);
  return `M${x0},${y0} A${rOuter},${rOuter} 0 ${large} 1 ${x1},${y1} L${x2},${y2} A${rInner},${rInner} 0 ${large} 0 ${x3},${y3} Z`;
}
