/**
 * The way the intro camera travels between two shots without going through anything (clearance.ts):
 * on one floor, straight when the line is clear, else along the building's walking grid (walk/path.ts
 * `findWalkPath` over the registered `Walkable`, the same obstacles walk mode collides with); between
 * floors, through the atrium column (across to it, up or down it, out again: never through a slab);
 * into and out of the building, through the middle pane of the front wall. Returns the points in between
 * (the two ends excluded). Pure over the walkable contract and the clearance test it is given.
 */
import type { Vec3 } from "@/domain/types";
import { floorOf, floorY, walkable, type FloorIndex, type FloorRect, type Walkable } from "@/engine/levels";
import { atriumOpening, HALF_D, HALF_W, rectContains } from "../building/plan";
import { findWalkPath, pathLength, type P2 } from "../walk/path";
import { gateInside, gateOutside, gateX, PASS_M, shaftAt, shaftExit } from "../introPath";

export type Clear = (p: Vec3) => boolean;

/** Where the camera may go: the clearance test, and per floor what still stands in the way above the desks, grown by `spare` (clearance.tallRects). */
export interface Space { clear: Clear; tall(floor: FloorIndex, spare: number): readonly FloorRect[] }

/** Grids tried in turn for a route above the desks: with room to spare round the tall things, with less, with none. */
const SPARES = [0.3, 0.12, 0];

/** The walking grid with only the tall obstacles, for a camera passing above the desks (one per obstacle list, so its grid is cached). */
const highWalkables = new WeakMap<readonly FloorRect[], Walkable>();
function highWalkable(tall: readonly FloorRect[]): Walkable {
  let w = highWalkables.get(tall);
  if (!w) {
    const base = walkable();
    w = { ...base, obstacles: () => tall };
    highWalkables.set(tall, w);
  }
  return w;
}

const STEP_M = 0.2;

/** The straight segment a → b is clear, sampled every 20 cm. */
export function segmentClear(a: Vec3, b: Vec3, clear: Clear): boolean {
  const n = Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]) / STEP_M));
  for (let i = 0; i <= n; i++) {
    const u = i / n;
    if (!clear([a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u])) return false;
  }
  return true;
}

export const insidePlate = (p: Vec3) => Math.abs(p[0]) < HALF_W && Math.abs(p[2]) < HALF_D && p[1] > -0.5 && p[1] < floorY(3);

/** A line blocked over a short stretch (someone standing by it, a corner) is passed with one wide bend: offsets tried (m)… */
const SWERVE_M = [0.5, 0.8, 1.1, 1.5, 2];
/** …while the bend stays gentle (radians, 35° in all), and the way at most this much longer than the line (m). */
const SWERVE_TURN = (35 * Math.PI) / 180;
const SWERVE_LONGER_M = 1.5;

/**
 * One wide bend round what blocks a → b (intro-2: with a person standing ~0.7 m from the line, the walking grid's
 * route round the desks swerved at near the jolt limit): the point off the middle of the blocked stretch, to one
 * side and then the other, nearest first, whose two legs are clear, with a gentle bend. Null when none is.
 */
function swerve(floor: FloorIndex, a: Vec3, b: Vec3, space: Space, minH: number): Vec3 | null {
  const len = Math.hypot(b[0] - a[0], b[2] - a[2]);
  if (len < 1) return null;
  const n = Math.max(2, Math.ceil(len / STEP_M));
  let first = -1;
  let last = -1;
  for (let i = 0; i <= n; i++) {
    const u = i / n;
    if (!space.clear([a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u])) { if (first < 0) first = i; last = i; }
  }
  if (first < 0) return null;
  const u = (first + last) / 2 / n;
  const nx = -(b[2] - a[2]) / len;
  const nz = (b[0] - a[0]) / len;
  const y = Math.max(a[1] + (b[1] - a[1]) * u, floorY(floor) + minH);
  const mid: Vec3 = [a[0] + (b[0] - a[0]) * u, y, a[2] + (b[2] - a[2]) * u];
  for (const d of SWERVE_M) {
    for (const side of [1, -1]) {
      const v: Vec3 = [mid[0] + nx * d * side, y, mid[2] + nz * d * side];
      const la = Math.hypot(v[0] - a[0], v[2] - a[2]);
      const lb = Math.hypot(b[0] - v[0], b[2] - v[2]);
      if (la + lb - len > SWERVE_LONGER_M) continue;
      const turn = Math.atan2(d, u * len) + Math.atan2(d, (1 - u) * len);
      if (turn > SWERVE_TURN) continue;
      if (space.clear(v) && segmentClear(a, v, space.clear) && segmentClear(v, b, space.clear)) return v;
    }
  }
  return null;
}

/** Over a floor's atrium opening (a void the column passes through). */
const overVoid = (p: Vec3) => {
  const o = atriumOpening(floorOf(p[1]));
  return !!o && rectContains(o, p[0], p[2], 0);
};

/**
 * On one floor, a → b: nothing when the line is clear, else the corners of a route, at heights eased from
 * a's to b's (never below `minH` over the floor). At eye level the route is the walking one, round the
 * desks; at the passing height only the tall things are in the way, so it keeps straighter.
 */
export function floorRoute(floor: FloorIndex, a: Vec3, b: Vec3, space: Space, minH = PASS_M): Vec3[] {
  return tryFloorRoute(floor, a, b, space, minH) ?? [];
}

/** As floorRoute, but null when the line is blocked and no grid finds a way round. */
function tryFloorRoute(floor: FloorIndex, a: Vec3, b: Vec3, space: Space, minH = PASS_M): Vec3[] | null {
  if (segmentClear(a, b, space.clear)) return [];
  const bend = swerve(floor, a, b, space, minH);
  if (bend) return [bend];
  // At the passing height only the tall things are in the way (more room first); at eye level the walking grid; else the walking grid too.
  const grids = [...(minH >= PASS_M - 1e-6 ? SPARES.map((g) => highWalkable(space.tall(floor, g))) : []), walkable()];
  let path: P2[] | null = null;
  for (const grid of grids) {
    path = findWalkPath(grid, floor, [a[0], a[2]], [b[0], b[2]]);
    if (path) break;
  }
  if (!path) return null;
  if (path.length < 3) return [];
  const total = pathLength(path) || 1;
  const out: Vec3[] = [];
  let run = 0;
  for (let i = 1; i < path.length - 1; i++) {
    run += Math.hypot(path[i][0] - path[i - 1][0], path[i][1] - path[i - 1][1]);
    const u = run / total;
    const y = Math.max(a[1] + (b[1] - a[1]) * u, floorY(floor) + minH);
    out.push([path[i][0], y, path[i][1]]);
  }
  return out;
}

/** The column's foot or head on a floor, reached from a point on it (an upper floor's opening is crossed from its back edge). */
function toShaft(floor: FloorIndex, from: Vec3, space: Space): Vec3[] {
  const y = Math.max(from[1], floorY(floor) + PASS_M);
  if (overVoid(from)) return [];
  if (floor === 0) return [...floorRoute(0, from, shaftAt(y), space)];
  const exit = shaftExit(floor);
  return [...floorRoute(floor, from, exit, space), exit];
}

/** The way between a point on a floor and the front wall: the nearest pane whose inside is clear and reachable from `p`. */
function viaGate(floor: FloorIndex, p: Vec3, space: Space): Vec3[] {
  const seen = new Set<number>();
  const panes: number[] = [];
  for (let dx = 0; dx <= 2 * HALF_W; dx += 1) {
    for (const x of dx ? [p[0] - dx, p[0] + dx] : [p[0]]) {
      if (Math.abs(x) > HALF_W) continue;
      const g = gateX(floor, x);
      if (!seen.has(g)) { seen.add(g); panes.push(g); }
    }
  }
  panes.sort((a, b) => Math.abs(a - p[0]) - Math.abs(b - p[0]));
  for (const g of panes) {
    const gin = gateInside(floor, g);
    const gout = gateOutside(floor, g);
    if (!space.clear(gin) || !segmentClear(gin, gout, space.clear)) continue;
    const route = tryFloorRoute(floor, p, gin, space);
    if (route) return [...route, gin, gout];
  }
  // Nothing clear: the nearest pane (the clearance check of the finished track reports it).
  const gin = gateInside(floor, p[0]);
  return [...floorRoute(floor, p, gin, space), gin, gateOutside(floor, p[0])];
}

/** Waypoints from the end of one shot to the start of the next (both ends excluded); in and out of the building by the nearest clear pane. */
export function transitVia(a: Vec3, b: Vec3, space: Space): Vec3[] {
  const aIn = insidePlate(a);
  const bIn = insidePlate(b);
  if (!aIn && !bIn) return [];
  if (aIn && !bIn) return viaGate(floorOf(a[1]), a, space);
  if (!aIn && bIn) return viaGate(floorOf(b[1]), b, space).reverse();
  const fa = floorOf(a[1]);
  const fb = floorOf(b[1]);
  if (fa === fb) return floorRoute(fa, a, b, space);
  // Between floors: out to the column, up or down it, back out onto the other floor.
  const up = toShaft(fa, a, space);
  const down = toShaft(fb, b, space).reverse();
  const ya = Math.max(a[1], floorY(fa) + PASS_M);
  const yb = Math.max(b[1], floorY(fb) + PASS_M);
  return [...up, shaftAt(ya), shaftAt(yb), ...down];
}

export type { P2 };
