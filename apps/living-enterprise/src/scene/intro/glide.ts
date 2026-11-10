/**
 * The glide's way past the people at work (intro/tour.ts): where it passes through, and which way its view turns towards
 * the people it passes. Split out of tour.ts for its size budget (G5); no behaviour of its own.
 */
import { dense } from "./ways";
import type { Vec3 } from "@/domain/types";
import { floorY, type FloorIndex } from "@/engine/levels";
import { HALF_D, HALF_W } from "../building/plan";
import { EYE_M } from "../introPath";
import { floorRoute, type Space } from "./routes";
import { unit } from "./ways";

const smooth = (a: number, b: number, x: number) => { const u = Math.max(0, Math.min(1, (x - a) / (b - a))); return u * u * (3 - 2 * u); };

/** The people the glide looks at: this near (m), and no further round from the way ahead than this (cosine). */
const PASSING_M: [number, number] = [1.5, 14];
const PASSING_COS = 0.2;

/** The direction of the people near `p` on the way ahead (weighted to the nearer and the more ahead), or null. */
export function towardPeople(p: Vec3, ahead: Vec3, heads: readonly Vec3[]): Vec3 | null {
  const flat = unit([ahead[0], 0, ahead[2]]);
  const sum: Vec3 = [0, 0, 0];
  let weight = 0;
  for (const h of heads) {
    const d: Vec3 = [h[0] - p[0], h[1] - p[1], h[2] - p[2]];
    const r = Math.hypot(d[0], d[2]);
    if (r < PASSING_M[0] || r > PASSING_M[1]) continue;
    const cos = (d[0] * flat[0] + d[2] * flat[2]) / r;
    if (cos < PASSING_COS) continue;
    const w = cos / r;
    const u = unit(d);
    sum[0] += u[0] * w; sum[1] += u[1] * w; sum[2] += u[2] * w;
    weight += w;
  }
  return weight > 0 ? unit(sum) : null;
}

/** The glide passes through a point with people around it: at most this much longer than the straight way (m)… */
const PASS_DETOUR_M = 10;
/** …scoring the people this near (m), not nearer than PASSING_M[0]; on a grid this fine (m), clear of the ends by this much (m). */
const PASS_AROUND_M = 5;
const PASS_GRID_M = 1.5;
const PASS_END_M = 4;

/** The points at eye level on floor `f` with people around them, within a small detour of a → b, the most people first (clear or not: the caller checks). */
function passingPoints(f: FloorIndex, a: Vec3, b: Vec3, heads: readonly Vec3[]): Vec3[] {
  const flat = (p: Vec3, q: Vec3) => Math.hypot(p[0] - q[0], p[2] - q[2]);
  const direct = flat(a, b);
  const y = floorY(f) + EYE_M;
  const found: { c: Vec3; score: number }[] = [];
  for (let x = -HALF_W + 2; x <= HALF_W - 2; x += PASS_GRID_M) {
    for (let z = -HALF_D + 2; z <= HALF_D - 2; z += PASS_GRID_M) {
      const c: Vec3 = [x, y, z];
      if (flat(a, c) < PASS_END_M || flat(c, b) < PASS_END_M || flat(a, c) + flat(c, b) - direct > PASS_DETOUR_M) continue;
      let score = 0;
      for (const h of heads) {
        const r = flat(c, h);
        if (r >= PASSING_M[0] && r <= PASS_AROUND_M) score += 1 - r / PASS_AROUND_M;
      }
      // Late in the glide rather than early: past the people at work, then up into the first frame.
      const along = ((c[0] - a[0]) * (b[0] - a[0]) + (c[2] - a[2]) * (b[2] - a[2])) / (direct * direct || 1);
      score *= 0.2 + smooth(0.15, 0.6, along) * (1 - smooth(0.85, 1.05, along));
      if (score > 0) found.push({ c, score });
    }
  }
  return found.sort((p, q) => q.score - p.score).map((x) => x.c);
}

/** A glide never doubles back: the way may turn at most this much where it passes the people (radians, 95°). */
const PASS_TURN_MAX = (95 * Math.PI) / 180;
/** Candidates tried, the most people first, before the glide takes the plain way. */
const PASS_TRIES = 12;
/** The heading change at `p` between the legs from `prev` and to `next`, in plan (radians). */
function planTurn(prev: Vec3, p: Vec3, next: Vec3): number {
  const a = Math.atan2(p[0] - prev[0], p[2] - prev[2]);
  const b = Math.atan2(next[0] - p[0], next[2] - p[2]);
  return Math.abs(Math.atan2(Math.sin(b - a), Math.cos(b - a)));
}

/**
 * The glide's corners from `a` to `b` on floor `f`, through the clear point with the most people around it whose
 * way does not double back on itself there and passes the fewest heads too near (`roomy` says where one is not) (a route into a pocket between desks and out the same aisle turns the
 * view round in a second); the plain way when none does.
 */
export function glideCorners(f: FloorIndex, a: Vec3, b: Vec3, heads: readonly Vec3[], space: Space, roomy: (p: Vec3) => boolean = () => true): Vec3[] {
  let tried = 0;
  const plain = floorRoute(f, a, b, space, EYE_M);
  let least = { skims: dense(a, plain, b).filter((p) => !roomy(p)).length + 1, way: plain };
  for (const pass of passingPoints(f, a, b, heads)) {
    if (!space.clear(pass)) continue;
    if (++tried > PASS_TRIES) break;
    const into = floorRoute(f, a, pass, space, EYE_M);
    const out = floorRoute(f, pass, b, space, EYE_M);
    const way = [...into, pass, ...out];
    // Past the people, not through them: a way that skims a head has it distorted across the near plane (film review).
    const skims = dense(a, way, b).filter((p) => !roomy(p)).length;
    if (skims < least.skims && planTurn(into[into.length - 1] ?? a, pass, out[0] ?? b) <= PASS_TURN_MAX) least = { skims, way };
    if (least.skims === 0) break;
  }
  return least.way;
}
