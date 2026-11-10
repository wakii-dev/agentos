/**
 * Deterministic pseudo-random series for DEMO trends (never Math.random / Date.now): the same
 * seed (worker id, mission id) always yields the same curve, so screenshots and E2E are stable.
 */

/** FNV-1a 32-bit hash of a string → uint32 seed. */
export function hashSeed(s: string): number {
  let h = 0x811c9dc5;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return h >>> 0;
}

/** mulberry32 PRNG — small, fast, deterministic. */
export function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export interface SeriesOptions {
  /** Relative noise amplitude (0..1), default 0.25. */
  noise?: number;
  /** Linear drift from first to last point as a share of the mean (e.g. 0.3 = +30 %), default 0.2. */
  trend?: number;
  /** Weekly dip for weekend days when the series is daily (index 0 = `weekStart`). */
  weekendDip?: { weekStart: number; factor: number };
}

/** `n` non-negative points that sum to `total`, shaped by a gentle trend + bounded noise. */
export function seededSeries(seed: string, n: number, total: number, opts: SeriesOptions = {}): number[] {
  if (n <= 0) return [];
  const rand = mulberry32(hashSeed(seed));
  const noise = opts.noise ?? 0.25;
  const trend = opts.trend ?? 0.2;
  const weights: number[] = [];
  for (let i = 0; i < n; i++) {
    const pos = n > 1 ? i / (n - 1) : 0;
    let w = 1 + trend * (pos - 0.5) + noise * (rand() * 2 - 1);
    if (opts.weekendDip) {
      const dow = (opts.weekendDip.weekStart + i) % 7;
      if (dow === 5 || dow === 6) w *= opts.weekendDip.factor;
    }
    weights.push(Math.max(0.05, w));
  }
  const sum = weights.reduce((a, b) => a + b, 0);
  return weights.map((w) => (total * w) / sum);
}

/** Running total of a series (for cumulative sparklines). */
export function cumulative(values: readonly number[]): number[] {
  const out: number[] = [];
  let acc = 0;
  for (const v of values) { acc += v; out.push(acc); }
  return out;
}

/** Day labels "01/10" … for a period (ISO dates, inclusive). */
export function dayLabels(fromIso: string, toIso: string): string[] {
  const from = new Date(fromIso);
  const to = new Date(toIso);
  const out: string[] = [];
  for (let d = new Date(from); d <= to; d.setUTCDate(d.getUTCDate() + 1)) {
    out.push(`${String(d.getUTCDate()).padStart(2, "0")}/${String(d.getUTCMonth() + 1).padStart(2, "0")}`);
  }
  return out;
}

/** Mon–Fri days between two ISO dates (inclusive). */
export function workingDays(fromIso: string, toIso: string): number {
  const from = new Date(fromIso);
  const to = new Date(toIso);
  let n = 0;
  for (let d = new Date(from); d <= to; d.setUTCDate(d.getUTCDate() + 1)) {
    const dow = d.getUTCDay();
    if (dow !== 0 && dow !== 6) n++;
  }
  return n;
}

/** 0 = Monday … 6 = Sunday for an ISO date (for the weekend dip). */
export function mondayIndex(iso: string): number {
  return (new Date(iso).getUTCDay() + 6) % 7;
}
