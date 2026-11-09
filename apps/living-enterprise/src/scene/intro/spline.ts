/**
 * C2-continuous tracks for the intro camera (position, look-at target and lens), as functions of tour
 * time. Each segment between two keys is a quintic Hermite that matches the value, the velocity and
 * the acceleration at both ends; the acceleration is zero at every key and the velocity is shared by
 * the two segments that meet there. So position, velocity and acceleration are continuous across every
 * join (no lurch, no jolt where two shots meet), and a track starts and ends at rest with zero
 * acceleration (an eased start and an eased stop, the orbit rig then takes over from rest).
 *
 * Velocities at interior keys: the time-weighted mean of the two neighbouring secant slopes (Bessel's
 * tangent: with keys timed by distance it is the direction of travel, and a corner bows a little to its
 * outside), capped at twice the slower neighbour's where the motion keeps its direction (SLOPE_CAP), so
 * a fast run into a slow one never backs up. A channel marked monotone (heights, the lens) is also set to zero
 * where it turns back, so it never overshoots a key. A key may give its own velocity (a shot's slow
 * dolly) or be marked `rest`. Linear motion (equal slopes) is reproduced exactly. Pure.
 */

export interface TrackKey {
  /** Tour seconds; strictly increasing along the track. */
  t: number;
  v: readonly number[];
  /** Arrive and leave at rest (zero velocity on every channel). */
  rest?: boolean;
  /** The velocity through this key, per channel (units per second), instead of the one derived from the neighbours. */
  vel?: readonly number[];
}

/** How a channel's velocity at a key is derived: `free` (Bessel, capped where the motion keeps its direction) or `monotone` (never overshoots a key). */
export type ChannelMode = "free" | "monotone";

export interface Track {
  readonly start: number;
  readonly end: number;
  readonly dims: number;
  readonly keys: readonly TrackKey[];
  /** Value at `t` (clamped to the track), written into `out`. */
  sample(t: number, out?: number[]): number[];
  velocity(t: number, out?: number[]): number[];
  acceleration(t: number, out?: number[]): number[];
}

/** Quintic Hermite basis with zero end accelerations: y0, h·m0, h·m1, y1 and their derivatives in u. */
function basis(u: number, order: 0 | 1 | 2): [number, number, number, number] {
  const u2 = u * u;
  const u3 = u2 * u;
  if (order === 0) {
    const u4 = u3 * u;
    const u5 = u4 * u;
    return [1 - 10 * u3 + 15 * u4 - 6 * u5, u - 6 * u3 + 8 * u4 - 3 * u5, -4 * u3 + 7 * u4 - 3 * u5, 10 * u3 - 15 * u4 + 6 * u5];
  }
  if (order === 1) {
    const u4 = u3 * u;
    return [-30 * u2 + 60 * u3 - 30 * u4, 1 - 18 * u2 + 32 * u3 - 15 * u4, -12 * u2 + 28 * u3 - 15 * u4, 30 * u2 - 60 * u3 + 30 * u4];
  }
  return [-60 * u + 180 * u2 - 120 * u3, -36 * u + 96 * u2 - 60 * u3, -24 * u + 84 * u2 - 60 * u3, 60 * u - 180 * u2 + 120 * u3];
}

/**
 * Where a channel keeps its direction, the velocity at a key is at most this many times the slower
 * neighbouring slope: for this quintic (zero accelerations at the keys) a segment stays monotone when
 * both its end velocities are within twice its secant slope (2.5 when one end is at rest), so a fast run
 * into a slow one never backs up and a monotone channel never overshoots.
 */
export const SLOPE_CAP = 2;

/** Velocity at an interior key for one channel (see the header and SLOPE_CAP); a monotone channel also stops where it turns back. */
export function keySlope(d0: number, d1: number, h0: number, h1: number, mode: ChannelMode = "free"): number {
  const m = (h1 * d0 + h0 * d1) / (h0 + h1);
  if (d0 * d1 <= 0) return mode === "monotone" ? 0 : m;
  const cap = SLOPE_CAP * Math.min(Math.abs(d0), Math.abs(d1));
  return Math.sign(m) * Math.min(Math.abs(m), cap);
}

/** A track through `keys`; `modes[c]` says how channel c's velocities are derived (default free). */
export function buildTrack(keys: readonly TrackKey[], modes: readonly ChannelMode[] = []): Track {
  if (keys.length < 2) throw new Error("intro track: at least two keys");
  const dims = keys[0].v.length;
  for (let i = 1; i < keys.length; i++) {
    if (!(keys[i].t > keys[i - 1].t)) throw new Error(`intro track: key ${i} at ${keys[i].t} s is not after ${keys[i - 1].t} s`);
    if (keys[i].v.length !== dims) throw new Error(`intro track: key ${i} has ${keys[i].v.length} channels, expected ${dims}`);
  }
  const n = keys.length;
  const slopes: number[][] = keys.map(() => new Array<number>(dims).fill(0));
  for (let i = 1; i < n - 1; i++) {
    if (keys[i].rest) continue;
    const given = keys[i].vel;
    if (given) { for (let c = 0; c < dims; c++) slopes[i][c] = given[c] ?? 0; continue; }
    const h0 = keys[i].t - keys[i - 1].t;
    const h1 = keys[i + 1].t - keys[i].t;
    for (let c = 0; c < dims; c++) {
      const d0 = (keys[i].v[c] - keys[i - 1].v[c]) / h0;
      const d1 = (keys[i + 1].v[c] - keys[i].v[c]) / h1;
      slopes[i][c] = keySlope(d0, d1, h0, h1, modes[c] ?? "free");
    }
  }
  const start = keys[0].t;
  const end = keys[n - 1].t;

  const segment = (t: number): number => {
    let lo = 0;
    let hi = n - 2;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (keys[mid].t <= t) lo = mid; else hi = mid - 1;
    }
    return lo;
  };

  const evaluate = (t: number, order: 0 | 1 | 2, out: number[]): number[] => {
    const tc = Math.min(end, Math.max(start, t));
    const i = segment(tc);
    const a = keys[i];
    const b = keys[i + 1];
    const h = b.t - a.t;
    const u = (tc - a.t) / h;
    const [h0, h1, h2, h3] = basis(u, order);
    const scale = order === 0 ? 1 : order === 1 ? 1 / h : 1 / (h * h);
    for (let c = 0; c < dims; c++) {
      out[c] = (h0 * a.v[c] + h1 * h * slopes[i][c] + h2 * h * slopes[i + 1][c] + h3 * b.v[c]) * scale;
    }
    // Outside the track the camera is at rest.
    if (order > 0 && (t < start || t > end)) out.fill(0, 0, dims);
    return out;
  };

  return {
    start,
    end,
    dims,
    keys,
    sample: (t, out = new Array<number>(dims)) => evaluate(t, 0, out),
    velocity: (t, out = new Array<number>(dims)) => evaluate(t, 1, out),
    acceleration: (t, out = new Array<number>(dims)) => evaluate(t, 2, out),
  };
}
