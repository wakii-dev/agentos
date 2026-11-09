/**
 * How smooth a camera track looks, measured on samples of its position alone (the way a viewer sees
 * it): velocity and acceleration from central differences, and how much they change across each join
 * against the most they change over the same span anywhere away from a join. A C2 track changes no
 * faster at a join than inside a shot (a ratio about 1 or less); a track whose velocity or acceleration
 * jumps at a join shows it there and nowhere else (a ratio far above 1). Pure; used by the tests.
 */

export const SAMPLE_H = 1 / 480;

const norm = (v: readonly number[]) => Math.hypot(...v);

export function sampled(at: (t: number) => number[], t: number, h = SAMPLE_H): { v: number[]; a: number[] } {
  const p0 = at(t - h);
  const p1 = at(t);
  const p2 = at(t + h);
  return { v: p2.map((x, i) => (x - p0[i]) / (2 * h)), a: p2.map((x, i) => (x - 2 * p1[i] + p0[i]) / (h * h)) };
}

export interface Spikes { dv: number; da: number; worstJoin: number | null }

export function joinSpikes(at: (t: number) => number[], joins: readonly number[], t0: number, t1: number, step = 0.01, h = SAMPLE_H): Spikes {
  const change = (t: number) => {
    const before = sampled(at, t - 2 * h, h);
    const after = sampled(at, t + 2 * h, h);
    return { dv: norm(after.v.map((x, i) => x - before.v[i])), da: norm(after.a.map((x, i) => x - before.a[i])) };
  };
  let inV = 1e-9;
  let inA = 1e-9;
  for (let t = t0 + 4 * h; t < t1 - 4 * h; t += step) {
    if (joins.some((j) => Math.abs(j - t) < 6 * h)) continue;
    const c = change(t);
    inV = Math.max(inV, c.dv);
    inA = Math.max(inA, c.da);
  }
  let dv = 0;
  let da = 0;
  let worstJoin: number | null = null;
  for (const j of joins) {
    if (j - 4 * h <= t0 || j + 4 * h >= t1) continue;
    const c = change(j);
    if (c.da / inA > da) worstJoin = j;
    dv = Math.max(dv, c.dv / inV);
    da = Math.max(da, c.da / inA);
  }
  return { dv, da, worstJoin };
}
