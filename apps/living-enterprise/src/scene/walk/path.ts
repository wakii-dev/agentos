/**
 * Auto-walk, pure: a route on one floor over the building's walkable grid (A* on 0.25 m cells, no
 * corner cutting, then straightened by line of sight), and where to stand in front of a colleague's
 * desk. Reads only the `Walkable` contract (src/engine/levels.ts), so it works on whatever the
 * building registers and on a fake in tests. People's own planner (floorplan.ts) is tied to the
 * single-floor obstacle boxes, so walk mode keeps its own over the contract.
 */
import type { FloorIndex, FloorRect, Walkable } from "@/engine/levels";
import { blocked, WALK_RADIUS } from "./physics";

export type P2 = [number, number];

const CELL = 0.25;
/** Plan a little wider than the body, so the route never grazes a corner. */
const MARGIN = 0.06;

interface Grid { cols: number; rows: number; x0: number; z0: number; cells: Uint8Array; bounds: FloorRect; obstacles: readonly FloorRect[] }

const grids = new WeakMap<readonly FloorRect[], Grid>();

function gridOf(w: Walkable, floor: FloorIndex): Grid {
  const obstacles = w.obstacles(floor);
  const hit = grids.get(obstacles);
  const bounds = w.bounds(floor);
  if (hit && hit.bounds.minX === bounds.minX && hit.bounds.maxX === bounds.maxX && hit.bounds.minZ === bounds.minZ && hit.bounds.maxZ === bounds.maxZ) return hit;
  const cols = Math.ceil((bounds.maxX - bounds.minX) / CELL) + 1;
  const rows = Math.ceil((bounds.maxZ - bounds.minZ) / CELL) + 1;
  const cells = new Uint8Array(cols * rows);
  for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) cells[r * cols + c] = blocked(bounds.minX + c * CELL, bounds.minZ + r * CELL, bounds, obstacles, WALK_RADIUS + MARGIN) ? 1 : 0;
  const g = { cols, rows, x0: bounds.minX, z0: bounds.minZ, cells, bounds, obstacles };
  grids.set(obstacles, g);
  return g;
}

/** A straight walk from a to b stays clear (sampled every 10 cm). */
export function lineClear(a: P2, b: P2, bounds: FloorRect, obstacles: readonly FloorRect[], r = WALK_RADIUS): boolean {
  const n = Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / 0.1));
  for (let i = 0; i <= n; i++) {
    const u = i / n;
    if (blocked(a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, bounds, obstacles, r)) return false;
  }
  return true;
}

/** Route from → to on a floor (the end points included), or null when there is none. */
export function findWalkPath(w: Walkable, floor: FloorIndex, from: P2, to: P2): P2[] | null {
  const g = gridOf(w, floor);
  const { bounds, obstacles } = g;
  if (blocked(to[0], to[1], bounds, obstacles)) return null;
  if (lineClear(from, to, bounds, obstacles)) return [from, to];
  const key = (c: number, r: number) => r * g.cols + c;
  const world = (k: number): P2 => [g.x0 + (k % g.cols) * CELL, g.z0 + Math.floor(k / g.cols) * CELL];
  const nearest = (p: P2): number | null => {
    const c0 = Math.round((p[0] - g.x0) / CELL);
    const r0 = Math.round((p[1] - g.z0) / CELL);
    let best: number | null = null;
    let bestD = Infinity;
    for (let dr = -4; dr <= 4; dr++) for (let dc = -4; dc <= 4; dc++) {
      const c = c0 + dc;
      const r = r0 + dr;
      if (c < 0 || r < 0 || c >= g.cols || r >= g.rows || g.cells[key(c, r)]) continue;
      const q = world(key(c, r));
      const d = Math.hypot(q[0] - p[0], q[1] - p[1]);
      if (d < bestD && lineClear(p, q, bounds, obstacles)) { bestD = d; best = key(c, r); }
    }
    return best;
  };
  const start = nearest(from);
  const goal = nearest(to);
  if (start === null || goal === null) return null;
  const gw = world(goal);
  const h = (k: number) => { const p = world(k); return Math.hypot(p[0] - gw[0], p[1] - gw[1]); };
  const cost = new Float64Array(g.cols * g.rows).fill(Infinity);
  const came = new Int32Array(g.cols * g.rows).fill(-1);
  const closed = new Uint8Array(g.cols * g.rows);
  cost[start] = 0;
  // Binary heap of [f, k].
  const heap: [number, number][] = [[h(start), start]];
  const push = (e: [number, number]) => { heap.push(e); let i = heap.length - 1; while (i > 0) { const p = (i - 1) >> 1; if (heap[p][0] <= heap[i][0]) break; [heap[p], heap[i]] = [heap[i], heap[p]]; i = p; } };
  const pop = (): [number, number] => {
    const top = heap[0];
    const last = heap.pop()!;
    if (heap.length) {
      heap[0] = last;
      let i = 0;
      for (;;) { const l = i * 2 + 1; const r = l + 1; let m = i; if (l < heap.length && heap[l][0] < heap[m][0]) m = l; if (r < heap.length && heap[r][0] < heap[m][0]) m = r; if (m === i) break; [heap[m], heap[i]] = [heap[i], heap[m]]; i = m; }
    }
    return top;
  };
  while (heap.length) {
    const [, k] = pop();
    if (closed[k]) continue;
    closed[k] = 1;
    if (k === goal) {
      const cells: P2[] = [];
      for (let cur = k; cur !== -1; cur = came[cur]) cells.unshift(world(cur));
      return straighten([from, ...cells, to], bounds, obstacles);
    }
    const c = k % g.cols;
    const r = Math.floor(k / g.cols);
    for (let dr = -1; dr <= 1; dr++) for (let dc = -1; dc <= 1; dc++) {
      if (!dc && !dr) continue;
      const nc = c + dc;
      const nr = r + dr;
      if (nc < 0 || nr < 0 || nc >= g.cols || nr >= g.rows) continue;
      const nk = key(nc, nr);
      if (closed[nk] || g.cells[nk]) continue;
      if (dc && dr && (g.cells[key(c + dc, r)] || g.cells[key(c, r + dr)])) continue;
      const nc2 = cost[k] + Math.hypot(dc, dr) * CELL;
      if (nc2 >= cost[nk]) continue;
      cost[nk] = nc2;
      came[nk] = k;
      push([nc2 + h(nk), nk]);
    }
  }
  return null;
}

function straighten(full: P2[], bounds: FloorRect, obstacles: readonly FloorRect[]): P2[] {
  const out: P2[] = [full[0]];
  let i = 0;
  while (i < full.length - 1) {
    let j = full.length - 1;
    while (j > i + 1 && !lineClear(full[i], full[j], bounds, obstacles)) j--;
    out.push(full[j]);
    i = j;
  }
  return out;
}

export function pathLength(p: readonly P2[]): number {
  let l = 0;
  for (let i = 1; i < p.length; i++) l += Math.hypot(p[i][0] - p[i - 1][0], p[i][1] - p[i - 1][1]);
  return l;
}

/** Somebody with a desk: position (world, y = floor) and the way the chair faces (local +z = towards the desk). */
export interface Desk {
  workstation: { position: readonly [number, number, number]; rotationY: number };
  /** Someone with a place of their own (demo/namedPeople.ts): where their head is, its height over the floor and seat-local z. The visitor stops in front of them. */
  frontHead?: { y: number; z: number };
}

/** Seat-local → world plan, honouring the chair's yaw (same as anchors.toWorld). */
export function seatToWorld(d: Desk, lx: number, lz: number): P2 {
  const [px, , pz] = d.workstation.position;
  const r = d.workstation.rotationY;
  return [px + lx * Math.cos(r) + lz * Math.sin(r), pz - lx * Math.sin(r) + lz * Math.cos(r)];
}

/**
 * Where a visitor stands to talk to someone at their desk, nearest first: beside the chair on either
 * side, a step back (at 1.6 m their head and monitor sit in the middle of the view, not filling it),
 * across the desk, behind the chair. Seat-local metres.
 */
/** A seated head sits this far forward of the chair's centre (anchors.SEATED_HEAD_Z). */
const HEAD_LEAN_M = 0.29;

/**
 * Where a visitor stops for someone with a place of their own, seat-local: in front of their desk, the nearest spot first, clear of its
 * platform (building/plan.ts HEAD_OF_TECH_PLINTH), at a distance that frames them with the desk and within the reticle's reach
 * (walk/interact.ts).
 */
export const FRONT_TALK_M = 3.6;
export const FRONT_SPOTS: P2[] = [[0, FRONT_TALK_M], [0.9, FRONT_TALK_M], [-0.9, FRONT_TALK_M]];

export const STAND_SPOTS: P2[] = [[1.6, 0.1], [-1.6, 0.1], [1.5, -0.75], [-1.5, -0.75], [0, 2.1], [0, -1.6]];

/** A seated head's height over the floor (anchors.HEAD_Y, both builds within 3 cm). */
const SEATED_HEAD_Y = 1.29;
/**
 * Standing to talk, the colleague's head sits this far (rad, ~7.5°) above the centre of the view (final-look review: at
 * the old 9° down-look the head sat on the reticle, so the walk prompt under it covered the face, and the dock at the foot
 * of the screen cut the torso). The prompt then reads on their chest and desk, the torso clears the dock, the head stays
 * well inside the reticle's cone (walk/interact.ts CONE_RAD).
 */
export const TALK_HEAD_OVER_CENTRE_RAD = 0.13;
/** In front of someone's own desk the view is held higher: the desk's front goes under the dock, and the board behind them stays whole. */
export const FRONT_HEAD_OVER_CENTRE_RAD = 0.05;

/** The pitch to stand at, from an eye at `eyeY` over the floor at plan point (x, z), talking to the person at desk `d`. */
export function talkPitch(d: Desk, x: number, z: number, eyeY: number): number {
  const [hx, hz] = seatToWorld(d, 0, d.frontHead?.z ?? HEAD_LEAN_M);
  return Math.atan2((d.frontHead?.y ?? SEATED_HEAD_Y) - eyeY, Math.hypot(hx - x, hz - z)) - (d.frontHead ? FRONT_HEAD_OVER_CENTRE_RAD : TALK_HEAD_OVER_CENTRE_RAD);
}

/** The free spot to stand at for a colleague, and the heading that faces them; null when none is free. */
export function standSpot(d: Desk, w: Walkable, floor: FloorIndex): { x: number; z: number; yaw: number } | null {
  const bounds = w.bounds(floor);
  const obstacles = w.obstacles(floor);
  // Face their head, which leans forward of the chair over the desk.
  const [hx, hz] = seatToWorld(d, 0, d.frontHead?.z ?? HEAD_LEAN_M);
  for (const [lx, lz] of d.frontHead ? FRONT_SPOTS : STAND_SPOTS) {
    const [x, z] = seatToWorld(d, lx, lz);
    if (!blocked(x, z, bounds, obstacles, WALK_RADIUS + MARGIN)) return { x, z, yaw: Math.atan2(hx - x, hz - z) };
  }
  return null;
}
