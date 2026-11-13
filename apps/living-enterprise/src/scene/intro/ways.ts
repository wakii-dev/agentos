/**
 * The camera keys of a move between two shots of the tour: the way's points (routes.ts) split into legs
 * of at most DENSE_M so the track keeps to the clear line between them, each point timed by how far
 * along the way it is under an ease (a move from one held shot to the next starts and ends gently), and
 * the aim turned by angle, not by sliding a look-at point (a point sliding past the camera whips the
 * view round): the view direction swings from the first shot's to the next's, the distance to what it
 * looks at eases between theirs. How long a move takes follows its length and how far the view turns,
 * so the camera keeps a calm speed indoors. Pure.
 */
import type { Vec3 } from "@/domain/types";
import type { CamKey } from "../introPath";

/** Points along a way no further apart than this, so the track keeps to the clear line between them. */
export const DENSE_M = 3;
/** Points nearer than this to the one before add nothing but a kink. */
const MERGE_M = 0.3;
/** Mean speed of a move inside the building, m/s (its peak is 1.5 times this under the in-out ease). */
export const INDOOR_M_PER_S = 4.6;
/**
 * Mean turn of the view during a move, rad/s. Under the in-out ease its peak is 1.5 times this, and a way's corners add to
 * it; 40°/s left the peak at 65°/s, the edge of the calm pan (tour.test), once the approval shot was chosen to show the
 * work in the approver's hands (final-fix, followCamera frontShot): 38°/s keeps it inside.
 */
export const TURN_RAD_PER_S = (38 * Math.PI) / 180;

export const dist = (a: Vec3, b: Vec3) => Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]);
export const lerp3 = (a: Vec3, b: Vec3, u: number): Vec3 => [a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u];
export const pathLen = (pts: readonly Vec3[]) => pts.slice(1).reduce((l, p, i) => l + dist(pts[i], p), 0);
const unit = (v: Vec3): Vec3 => { const l = Math.hypot(...v) || 1; return [v[0] / l, v[1] / l, v[2] / l]; };
const dirOf = (k: Pick<CamKey, "pos" | "tgt">): Vec3 => unit([k.tgt[0] - k.pos[0], k.tgt[1] - k.pos[1], k.tgt[2] - k.pos[2]]);

/** The angle between two view directions, radians. */
export function turnOf(a: Pick<CamKey, "pos" | "tgt">, b: Pick<CamKey, "pos" | "tgt">): number {
  const p = dirOf(a);
  const q = dirOf(b);
  return Math.acos(Math.max(-1, Math.min(1, p[0] * q[0] + p[1] * q[1] + p[2] * q[2])));
}

/**
 * Blend of two unit view directions as a camera operator turns: the heading (yaw) the short way round and the
 * tilt (pitch) in step, so the blend's tilt always lies between its ends' and the horizon stays level. A
 * spherical blend of two nearly opposite, slightly lowered directions runs its great circle through the floor
 * under the lens (the 15.8–19.5 s dive of the showcase render); this one never tilts past either end. Opposite
 * headings turn one fixed way; a straight-down or straight-up end takes the other's heading.
 */
export function slerpDir(a: Vec3, b: Vec3, u: number): Vec3 {
  const flatA = Math.hypot(a[0], a[2]);
  const flatB = Math.hypot(b[0], b[2]);
  const pa = Math.atan2(a[1], flatA);
  const pb = Math.atan2(b[1], flatB);
  const ya = flatA > 1e-6 ? Math.atan2(a[0], a[2]) : Math.atan2(b[0], b[2]);
  const yb = flatB > 1e-6 ? Math.atan2(b[0], b[2]) : ya;
  let dy = yb - ya;
  while (dy > Math.PI) dy -= 2 * Math.PI;
  while (dy <= -Math.PI) dy += 2 * Math.PI;
  const yaw = ya + dy * u;
  const pitch = pa + (pb - pa) * u;
  const c = Math.cos(pitch);
  return [Math.sin(yaw) * c, Math.sin(pitch), Math.cos(yaw) * c];
}

/** The way's points between its ends: long legs split, near-duplicates left out. */
export function dense(a: Vec3, via: readonly Vec3[], b: Vec3): Vec3[] {
  const out: Vec3[] = [];
  let prev = a;
  for (const p of [...via, b]) {
    const d = dist(prev, p);
    const n = Math.floor(d / DENSE_M);
    for (let i = 1; i <= n; i++) if (d - (i * d) / (n + 1) > MERGE_M) out.push(lerp3(prev, p, i / (n + 1)));
    if (p !== b && d > MERGE_M) out.push(p);
    prev = out[out.length - 1] ?? a;
  }
  return out;
}

/** Sideways steps (m) a point of the way may take round someone: the walking grid knows of no person up from their desk, nor how near the lens a head may pass. */
const DODGE_M = [0.5, -0.5, 0.9, -0.9, 1.3, -1.3, 1.7, -1.7];
/**
 * The way's points moved aside, gently, where they pass too near someone (film review: a distorted head cut off in the foreground of the glide):
 * a point takes the first step aside allowed by the widest of `wide`, then the next, then `clear`; the steps are then spread to the points
 * around, so the way bends early instead of swerving, and a spread step is kept only where it is clear.
 */
export function dodged(pts: Vec3[], clear: (p: Vec3) => boolean, ...wide: ((p: Vec3) => boolean)[]): Vec3[] {
  const dirs = pts.map((_, i) => { const [q, r] = [pts[Math.max(0, i - 1)], pts[Math.min(pts.length - 1, i + 1)]]; return unit([r[0] - q[0], 0, r[2] - q[2]]); });
  const at = (i: number, d: number): Vec3 => [pts[i][0] - dirs[i][2] * d, pts[i][1], pts[i][2] + dirs[i][0] * d];
  let steps = pts.map((p, i) => {
    for (const ok of [...wide, clear]) {
      if (ok(p)) return 0;
      const d = DODGE_M.find((e) => ok(at(i, e)));
      if (d !== undefined) return d;
    }
    return 0;
  });
  for (let pass = 0; pass < 2; pass++) steps = steps.map((d, i) => (Math.abs(steps[i - 1] ?? 0) + Math.abs(steps[i + 1] ?? 0) === 0 ? d : (2 * d + (steps[i - 1] ?? 0) + (steps[i + 1] ?? 0)) / 4));
  return pts.map((p, i) => { const q = at(i, steps[i]); return clear(q) ? q : p; });
}

export type Ease = "in-out" | "out" | "none";

/** The share of the way covered at time share `u` (smoothstep for in-out; quadratic ease-out). */
export function covered(u: number, ease: Ease): number {
  if (ease === "in-out") return u * u * (3 - 2 * u);
  if (ease === "out") return 1 - (1 - u) * (1 - u);
  return u;
}

/** The time share at which the share `d` of the way is covered (inverse of `covered`, by bisection). */
export function timeShare(d: number, ease: Ease): number {
  let lo = 0;
  let hi = 1;
  for (let i = 0; i < 40; i++) {
    const mid = (lo + hi) / 2;
    if (covered(mid, ease) < d) lo = mid; else hi = mid;
  }
  return (lo + hi) / 2;
}

/**
 * How long a move of this length, turning the view this far, takes indoors (clamped to `range`). `hurry` quickens
 * the travel only: the view never turns faster than its calm pace, however short the tour must be.
 */
export function moveSeconds(length: number, turn: number, range: readonly [number, number], hurry = 1): number {
  return Math.max(range[0], Math.min(range[1], Math.max(length / INDOOR_M_PER_S / hurry, turn / TURN_RAD_PER_S)));
}

/** Seconds of the way's timing added per radian the way turns at a point: the camera slows into a corner and out of it. */
export const CORNER_S_PER_RAD = 0.3;

/**
 * The keys between `a` and `b` along `via`. Each point is timed by how much of the way's weight lies before
 * it under the ease: a leg weighs its length times its pace (`pace(p, q)`, seconds per metre: indoors by
 * default; a move out of the building passes a faster pace outside), and every point where the way turns
 * adds CORNER_S_PER_RAD per radian, half to each leg, so a corner is taken slowly. The aim: by default the
 * view direction swings from a's to b's in step with the move; `look(u, p)` may give the direction at a
 * point instead (the glide looks ahead along its way), `u` being the share of the way's length.
 */
export function wayKeys(a: CamKey, b: CamKey, via: readonly Vec3[], ease: Ease = "in-out", look?: (u: number, p: Vec3, next: Vec3) => Vec3, pace?: (p: Vec3, q: Vec3) => number): CamKey[] {
  const pts = dense(a.pos, via, b.pos);
  const all = [a.pos, ...pts, b.pos];
  const total = pathLen(all) || 1;
  const turnAt = (j: number) => (j <= 0 || j >= all.length - 1 ? 0 : angle(unit(sub(all[j], all[j - 1])), unit(sub(all[j + 1], all[j]))));
  const legW = all.slice(1).map((p, j) => dist(all[j], p) * (pace ? pace(all[j], p) : 1 / INDOOR_M_PER_S) + (CORNER_S_PER_RAD * (turnAt(j) + turnAt(j + 1))) / 2);
  const totalW = legW.reduce((x, y) => x + y, 0) || 1;
  const da = dirOf(a);
  const db = dirOf(b);
  const ra = dist(a.pos, a.tgt);
  const rb = dist(b.pos, b.tgt);
  let run = 0;
  let runW = 0;
  return pts.map((p, i) => {
    run += dist(all[i], p);
    runW += legW[i];
    const share = run / total;
    const u = timeShare(runW / totalW, ease);
    const d = look ? look(share, p, all[i + 2]) : slerpDir(da, db, covered(u, "in-out"));
    const r = ra + (rb - ra) * share;
    return { t: a.t + (b.t - a.t) * u, pos: p, tgt: [p[0] + d[0] * r, p[1] + d[1] * r, p[2] + d[2] * r], fov: a.fov + (b.fov - a.fov) * share };
  });
}

const sub = (p: Vec3, q: Vec3): Vec3 => [p[0] - q[0], p[1] - q[1], p[2] - q[2]];

/** The angle between two unit directions, radians. */
const angle = (p: Vec3, q: Vec3) => Math.acos(Math.max(-1, Math.min(1, p[0] * q[0] + p[1] * q[1] + p[2] * q[2])));

/**
 * The aim made calm: where the view turns faster than `maxRadPerS` from one key to the next, the turn is
 * spread over the keys around it (each moved part of the way towards the blend of its neighbours, pass after
 * pass), so a corner of the way or a look round does not whip the view. Keys for which `fixed` is true (the
 * shots' own frames, the opening) keep their aim; every key keeps its position, lens and distance to what it
 * looks at. Returns new keys.
 */
export function calmAim(keys: readonly CamKey[], maxRadPerS: number, fixed: (k: CamKey) => boolean, passes = 120): CamKey[] {
  const d = keys.map(dirOf);
  const r = keys.map((k) => dist(k.pos, k.tgt));
  const free = keys.map((k, i) => i > 0 && i < keys.length - 1 && !fixed(k));
  const rate = (i: number) => angle(d[i], d[i + 1]) / Math.max(1e-3, keys[i + 1].t - keys[i].t);
  for (let pass = 0; pass < passes; pass++) {
    let moved = false;
    for (let i = 1; i < keys.length - 1; i++) {
      if (!free[i] || Math.max(rate(i - 1), rate(i)) <= maxRadPerS) continue;
      const h0 = keys[i].t - keys[i - 1].t;
      const h1 = keys[i + 1].t - keys[i].t;
      d[i] = slerpDir(d[i], slerpDir(d[i - 1], d[i + 1], h0 / (h0 + h1)), 0.5);
      moved = true;
    }
    if (!moved) break;
  }
  return keys.map((k, i) => (free[i] ? { ...k, tgt: [k.pos[0] + d[i][0] * r[i], k.pos[1] + d[i][1] * r[i], k.pos[2] + d[i][2] * r[i]] } : k));
}

export { dirOf, unit };
