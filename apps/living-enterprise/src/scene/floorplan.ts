/**
 * The office's floor plan as data, and walking routes through it: one source for where things
 * stand (the building and furniture read their positions from here), so a route can never pass
 * through a desk, a column or a glass wall that the renderer draws. Pure: no three.js, no canvas.
 */
import type { Department, Worker } from "@/domain/types";

/** What the plan needs to know about whoever sits at a desk, digital or human. */
export type Seated = Pick<Worker, "id" | "department" | "workstation" | "baseState">;
import { MEETING_ROOM, OFFICE } from "@/engine/presets";
import { floorOf, type FloorIndex, type FloorRect } from "@/engine/levels";
import { DEPARTMENT_FLOOR } from "@/demo/layout";
import { fixturesOn, fixtureRect, RECEPTION, rectDistance, staticObstacles } from "./building/plan";

export type P2 = [number, number];

/**
 * Stage 5 floor (48×40 m, ten pods in three rows, src/demo/layout.ts): columns stand in the cross aisles
 * between the pod columns (x = ±10), and at the back and front of the floor; plants in the corners, on the
 * side walls level with the aisles, beside the meeting room and either side of the entrance.
 */
export const COLUMN_XY: P2[] = [[-10, -15], [10, -15], [-10, -4.2], [10, -4.2], [-10, 5], [10, 5], [-10, 15.5], [10, 15.5]];

export const PLANT_SPOTS: [number, number, number][] = [
  [-23.2, 0, 19.1], [23.2, 0, 19.1], [-23.2, 0, -19.1], [23.2, 0, -19.1], [-7.7, 0, 19.2], [7.7, 0, 19.2],
  [-7.2, 0, -17.6], [7.2, 0, -17.6], [-23.3, 0, -4.2], [23.3, 0, -4.2], [-23.3, 0, 5], [23.3, 0, 5],
];

export const RECEPTION_Z = RECEPTION.z;
export const LOUNGE_Z = OFFICE.depth / 2 - 1.3;

/** A lounge (rug of 1.7 m radius, two armchairs) needs this much clear floor around its centre. */
const LOUNGE_CLEARANCE_M = 2.6;

/**
 * Inset corner of the zone with the most clearance from desks, columns and trees; `null` when no corner
 * has room for a lounge (Stage 5: a zone full of desks gets none rather than a lounge inside a pod).
 */
/** The floor a person sits on, and the floor a department's zone is on (src/demo/layout.ts). */
export const floorOfSeat = (p: Pick<Seated, "workstation">): FloorIndex => floorOf(p.workstation.position[1] ?? 0);
export const floorOfDepartment = (d: Pick<Department, "id">): FloorIndex => DEPARTMENT_FLOOR[d.id] ?? 0;

export function loungeSpot(dept: Department, everyone: Seated[]): P2 | null {
  const { x, z, w, d } = dept.zone;
  const floor = floorOfDepartment(dept);
  const workers = everyone.filter((k) => floorOfSeat(k) === floor);
  const furniture: FloorRect[] = fixturesOn(floor).map(fixtureRect);
  const hx = w / 2 - 2.4;
  const hz = d / 2 - 2.4;
  const fixed: P2[] = [...COLUMN_XY, ...PLANT_SPOTS.map((p): P2 => [p[0], p[2]])];
  const blockers: P2[] = [...fixed, ...workers.flatMap((k): P2[] => [[k.workstation.position[0], k.workstation.position[2]], fromSeat(k, 0, 0.8)])];
  const corners: P2[] = [[x - hx, z - hz], [x + hx, z - hz], [x - hx, z + hz], [x + hx, z + hz]];
  let best: P2 | null = null;
  let bestClear = LOUNGE_CLEARANCE_M;
  const room = MEETING_ROOM_BOX;
  for (const c of corners) {
    if (Math.abs(c[0] - room.x) < room.hx + 2 && Math.abs(c[1] - room.z) < room.hz + 2) continue;
    if (Math.abs(c[0]) > OFFICE.width / 2 - 2 || Math.abs(c[1]) > OFFICE.depth / 2 - 2) continue;
    const clear = Math.min(...blockers.map((b) => Math.hypot(b[0] - c[0], b[1] - c[1])), ...furniture.map((r) => rectDistance(r, c[0], c[1]) + 1));
    if (clear >= bestClear) { bestClear = clear; best = c; }
  }
  return best;
}

/** Along the zone's back edge, clear of any desk, wherever the data puts the desks; `null` when the edge is full. */
export function credenzaAt(d: Department, everyone: Seated[]): P2 | null {
  const z = d.zone.z - d.zone.d / 2 + 0.7;
  const floor = floorOfDepartment(d);
  const desks = everyone.filter((w) => floorOfSeat(w) === floor).map((w) => fromSeat(w, 0, 0.4));
  const furniture = fixturesOn(floor).map(fixtureRect);
  const clearOfRoom = (x: number) => Math.abs(x - MEETING_ROOM.x) > MEETING_ROOM.w / 2 + 2 || z > MEETING_ROOM.z + MEETING_ROOM.d / 2 + 0.5 || z < MEETING_ROOM.z - MEETING_ROOM.d / 2 - 0.5;
  for (const dx of [0, -2.6, 2.6, -4.4, 4.4, -8, 8, -12, 12]) {
    const x = d.zone.x + dx;
    if (Math.abs(x - d.zone.x) > d.zone.w / 2 - 1.8) continue;
    if (clearOfRoom(x) && desks.every(([px, pz]) => Math.abs(px - x) > 2.9 || Math.abs(pz - z) > 1.5) && furniture.every((r) => rectDistance(r, x, z) > 2.2)) return [x, z];
  }
  return null;
}

/** Where everyone looks when asking for sign-off: the executive end of the floor, past reception. */
export const SIGN_OFF_POINT: P2 = [0, RECEPTION_Z - 5.4];

/** An oriented rectangle on the floor. */
export interface Box { x: number; z: number; hx: number; hz: number; yaw: number }

/** Seat-local → world, in the same convention as anchors.toWorld (local +z is forward). */
export function fromSeat(worker: Seated, lx: number, lz: number): P2 {
  const [px, , pz] = worker.workstation.position;
  const r = worker.workstation.rotationY;
  return [px + lx * Math.cos(r) + lz * Math.sin(r), pz - lx * Math.sin(r) + lz * Math.cos(r)];
}

/**
 * What a walker steers round on the floor(s) of `workers`: their desks and chairs, the columns and
 * plants, the building's fixed furniture (src/scene/building/plan.ts) and the zones' credenzas and
 * lounges. One floor's people give that floor; a roster across floors gives every floor at once (the
 * pods of different floors never overlap in plan, src/demo/layout.ts).
 */
export function floorObstacles(workers: Seated[], departments: Department[], only?: FloorIndex): Box[] {
  const boxes: Box[] = [];
  const floors = new Set<FloorIndex>(only !== undefined ? [only] : workers.length ? workers.map(floorOfSeat) : [0]);
  if (only !== undefined) workers = workers.filter((w) => floorOfSeat(w) === only);
  const axis = (x: number, z: number, hx: number, hz: number) => boxes.push({ x, z, hx, hz, yaw: 0 });
  for (const w of workers) {
    const r = w.workstation.rotationY;
    const [dx, dz] = fromSeat(w, 0, 0.78);
    boxes.push({ x: dx, z: dz, hx: 0.75, hz: 0.36, yaw: r });
    const [sx, sz] = fromSeat(w, 0, 0);
    boxes.push({ x: sx, z: sz, hx: 0.3, hz: 0.35, yaw: r });
  }
  for (const [x, z] of COLUMN_XY) axis(x, z, 0.28, 0.28);
  for (const [x, , z] of PLANT_SPOTS) axis(x, z, 0.34, 0.34);
  const seen = new Set<string>();
  for (const f of floors) {
    for (const r of staticObstacles(f)) {
      const key = `${r.minX}|${r.maxX}|${r.minZ}|${r.maxZ}`;
      if (seen.has(key)) continue;
      seen.add(key);
      axis((r.minX + r.maxX) / 2, (r.minZ + r.maxZ) / 2, (r.maxX - r.minX) / 2, (r.maxZ - r.minZ) / 2);
    }
  }
  for (const d of departments) {
    if (!floors.has(floorOfDepartment(d))) continue;
    const c = credenzaAt(d, workers);
    if (c) axis(c[0], c[1], 1.75, 0.28);
    const l = loungeSpot(d, workers);
    if (l) axis(l[0], l[1], 1.45, 0.45);
  }
  return boxes;
}

/**
 * A bucket grid over an obstacle array, so `blockedAt` tests the few boxes near a point instead of all
 * ~180 (Stage 6A: route planning spent its time here, ~20 ms a pair). Same answer as the plain scan:
 * every box sits in each bucket its bounding circle touches, and a query looks at every bucket within
 * its inflation. Built once per array; an array that changed length since is re-indexed.
 */
const BUCKET_M = 2;
interface BoxIndex { n: number; minX: number; minZ: number; cols: number; rows: number; cells: Int32Array[]; cos: Float64Array; sin: Float64Array }
const indexes = new WeakMap<Box[], BoxIndex>();
const NO_BOXES = new Int32Array(0);

function indexOf(boxes: Box[]): BoxIndex {
  const hit = indexes.get(boxes);
  if (hit && hit.n === boxes.length) return hit;
  const minX = -OFFICE.width / 2 - BUCKET_M;
  const minZ = -OFFICE.depth / 2 - BUCKET_M;
  const cols = Math.ceil((OFFICE.width + 2 * BUCKET_M) / BUCKET_M) + 1;
  const rows = Math.ceil((OFFICE.depth + 2 * BUCKET_M) / BUCKET_M) + 1;
  const lists: number[][] = Array.from({ length: cols * rows }, () => []);
  const cos = new Float64Array(boxes.length);
  const sin = new Float64Array(boxes.length);
  boxes.forEach((b, i) => {
    cos[i] = Math.cos(b.yaw);
    sin[i] = Math.sin(b.yaw);
    const r = Math.hypot(b.hx, b.hz);
    const c0 = Math.max(0, Math.floor((b.x - r - minX) / BUCKET_M));
    const c1 = Math.min(cols - 1, Math.floor((b.x + r - minX) / BUCKET_M));
    const r0 = Math.max(0, Math.floor((b.z - r - minZ) / BUCKET_M));
    const r1 = Math.min(rows - 1, Math.floor((b.z + r - minZ) / BUCKET_M));
    for (let row = r0; row <= r1; row++) for (let c = c0; c <= c1; c++) lists[row * cols + c].push(i);
  });
  const out: BoxIndex = { n: boxes.length, minX, minZ, cols, rows, cells: lists.map((l) => (l.length ? Int32Array.from(l) : NO_BOXES)), cos, sin };
  indexes.set(boxes, out);
  return out;
}

export function blockedAt(x: number, z: number, boxes: Box[], inflate: number): boolean {
  if (Math.abs(x) > OFFICE.width / 2 - inflate - 0.15 || Math.abs(z) > OFFICE.depth / 2 - inflate - 0.15) return true;
  const ix = indexOf(boxes);
  const pad = Math.max(0, inflate) * Math.SQRT2;
  const c0 = Math.max(0, Math.floor((x - pad - ix.minX) / BUCKET_M));
  const c1 = Math.min(ix.cols - 1, Math.floor((x + pad - ix.minX) / BUCKET_M));
  const r0 = Math.max(0, Math.floor((z - pad - ix.minZ) / BUCKET_M));
  const r1 = Math.min(ix.rows - 1, Math.floor((z + pad - ix.minZ) / BUCKET_M));
  for (let row = r0; row <= r1; row++) {
    for (let col = c0; col <= c1; col++) {
      const cell = ix.cells[row * ix.cols + col];
      for (let k = 0; k < cell.length; k++) {
        const i = cell[k];
        const b = boxes[i];
        const dx = x - b.x;
        const dz = z - b.z;
        const c = ix.cos[i];
        const s = ix.sin[i];
        const lx = dx * c - dz * s;
        const lz = dx * s + dz * c;
        if (Math.abs(lx) < b.hx + inflate && Math.abs(lz) < b.hz + inflate) return true;
      }
    }
  }
  return false;
}

/** Half a shoulder width: how far a walker keeps from anything. */
export const BODY_RADIUS = 0.34;

/** How far round from straight ahead to look at someone, best first. Straight on, the monitor is in the way; past 80°, it is their ear. */
const FACE_ANGLES_DEG = [52, 40, 64, 76];
const FACE_DISTANCE_M = 3.0;
/** Seated, the head leans this far forward of the chair's centre. */
const HEAD_Z = 0.29;

function clearOfBoxes(from: P2, to: P2, boxes: Box[], inflate: number, until: number): boolean {
  for (let u = 0.04; u < until; u += 0.04) {
    if (blockedAt(from[0] + (to[0] - from[0]) * u, from[1] + (to[1] - from[1]) * u, boxes, inflate)) return false;
  }
  return true;
}

/**
 * Where to stand to see someone's face: three-quarter from the front, on whichever side has room,
 * clear of the monitor and of neighbours. Never behind them. `scale` stands further back for a wider
 * shot, `turnedTo` is the side (+1: their local +x) they are looking towards. Nearby furniture is
 * judged at decreasing clearance; pillars and plants fade by themselves.
 */
export function closeupSpot(worker: Seated, boxes: Box[], scale = 1, turnedTo: 1 | -1 = 1): P2 {
  const head = fromSeat(worker, 0, HEAD_Z);
  // Each angle on the side the head is turned towards first, or one sees the back of it.
  const spots = [1, 1.2, 0.85].flatMap((far) => FACE_ANGLES_DEG.flatMap((deg) => [turnedTo, -turnedTo].map((side) => {
    const a = (deg * Math.PI) / 180;
    return fromSeat(worker, side * Math.sin(a) * FACE_DISTANCE_M * far * scale, HEAD_Z + Math.cos(a) * FACE_DISTANCE_M * far * scale);
  })));
  for (const clearance of [0.8, 0.5, 0.25]) {
    for (const spot of spots) {
      if (blockedAt(spot[0], spot[1], boxes, clearance)) continue;
      // Stop short of the person: their own desk and chair are meant to be in shot.
      if (clearOfBoxes(spot, head, boxes, 0.12, 0.6)) return spot;
    }
  }
  return spots.find((spot) => !blockedAt(spot[0], spot[1], boxes, 0)) ?? spots[0];
}

/** Is there a clear line to a point, ignoring what stands in the last part of the way? */
export function sightClear(from: P2, to: P2, boxes: Box[], inflate: number, until = 0.8): boolean {
  return clearOfBoxes(from, to, boxes, inflate, until);
}

/** A person's monitor, as seen from the floor: what a camera must not look through. */
export function monitorBox(worker: Seated): Box {
  const [x, z] = fromSeat(worker, 0, 0.965);
  return { x, z, hx: 0.34, hz: 0.04, yaw: worker.workstation.rotationY };
}

/** The one thing on the floor tall enough that no camera should be inside it or look through it. */
export const MEETING_ROOM_BOX: Box = { x: MEETING_ROOM.x, z: MEETING_ROOM.z, hx: MEETING_ROOM.w / 2, hz: MEETING_ROOM.d / 2, yaw: 0 };

const CELL = 0.4;

function lineClear(a: P2, b: P2, boxes: Box[]): boolean {
  const dist = Math.hypot(b[0] - a[0], b[1] - a[1]);
  const steps = Math.max(1, Math.ceil(dist / 0.1));
  for (let i = 0; i <= steps; i++) {
    const u = i / steps;
    if (blockedAt(a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, boxes, BODY_RADIUS)) return false;
  }
  return true;
}

export interface Route { points: P2[]; cum: number[]; length: number }

function makeRoute(points: P2[]): Route {
  const cum = [0];
  for (let i = 1; i < points.length; i++) cum.push(cum[i - 1] + Math.hypot(points[i][0] - points[i - 1][0], points[i][1] - points[i - 1][1]));
  return { points, cum, length: cum[cum.length - 1] };
}

const grids = new WeakMap<Box[], Uint8Array>();
function gridOf(boxes: Box[], cols: number, rows: number, worldOf: (c: number, r: number) => P2): Uint8Array {
  const hit = grids.get(boxes);
  if (hit) return hit;
  const grid = new Uint8Array(cols * rows);
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const [x, z] = worldOf(c, r);
      grid[r * cols + c] = blockedAt(x, z, boxes, BODY_RADIUS) ? 1 : 0;
    }
  }
  grids.set(boxes, grid);
  return grid;
}

/** Shortest aisle route (A* on a grid, then straightened), or null if there is none. */
export function findRoute(from: P2, to: P2, boxes: Box[]): Route | null {
  if (blockedAt(from[0], from[1], boxes, BODY_RADIUS) || blockedAt(to[0], to[1], boxes, BODY_RADIUS)) return null;
  if (lineClear(from, to, boxes)) return makeRoute([from, to]);
  const cols = Math.ceil(OFFICE.width / CELL) + 1;
  const rows = Math.ceil(OFFICE.depth / CELL) + 1;
  const worldOf = (c: number, r: number): P2 => [-OFFICE.width / 2 + c * CELL, -OFFICE.depth / 2 + r * CELL];
  const cellOf = (p: P2): [number, number] => [Math.round((p[0] + OFFICE.width / 2) / CELL), Math.round((p[1] + OFFICE.depth / 2) / CELL)];
  const key = (c: number, r: number) => r * cols + c;
  const grid = gridOf(boxes, cols, rows, worldOf);
  const nearestFree = (p: P2): [number, number] | null => {
    const [c0, r0] = cellOf(p);
    let best: [number, number] | null = null;
    let bestD = Infinity;
    for (let dr = -3; dr <= 3; dr++) {
      for (let dc = -3; dc <= 3; dc++) {
        const c = c0 + dc;
        const r = r0 + dr;
        if (c < 0 || r < 0 || c >= cols || r >= rows) continue;
        const w = worldOf(c, r);
        if (blockedAt(w[0], w[1], boxes, BODY_RADIUS) || !lineClear(p, w, boxes)) continue;
        const d = Math.hypot(w[0] - p[0], w[1] - p[1]);
        if (d < bestD) { bestD = d; best = [c, r]; }
      }
    }
    return best;
  };
  const start = nearestFree(from);
  const goal = nearestFree(to);
  if (!start || !goal) return null;
  const goalW = worldOf(goal[0], goal[1]);
  const n = cols * rows;
  const g = new Float64Array(n).fill(Infinity);
  const came = new Int32Array(n).fill(-1);
  const closed = new Uint8Array(n);
  g[key(start[0], start[1])] = 0;
  // Pops the lowest f, the earliest pushed among equals: the same order as the linear scan this replaced.
  const open = new MinHeap();
  open.push(Math.hypot(...(worldOf(start[0], start[1]).map((v, i) => v - goalW[i]) as P2)), key(start[0], start[1]));
  while (open.size > 0) {
    const k = open.pop();
    const c = k % cols;
    const r = Math.floor(k / cols);
    if (closed[k]) continue;
    closed[k] = 1;
    if (c === goal[0] && r === goal[1]) {
      const path: P2[] = [];
      for (let cur = k; cur !== -1; cur = came[cur]) path.unshift(worldOf(cur % cols, Math.floor(cur / cols)));
      // Straighten: from each point, jump to the furthest point still in clear sight.
      const full: P2[] = [from, ...path, to];
      const out: P2[] = [from];
      let i = 0;
      while (i < full.length - 1) {
        let j = full.length - 1;
        while (j > i + 1 && !lineClear(full[i], full[j], boxes)) j--;
        out.push(full[j]);
        i = j;
      }
      return makeRoute(out);
    }
    for (let dr = -1; dr <= 1; dr++) {
      for (let dc = -1; dc <= 1; dc++) {
        if (dc === 0 && dr === 0) continue;
        const nc = c + dc;
        const nr = r + dr;
        if (nc < 0 || nr < 0 || nc >= cols || nr >= rows || closed[key(nc, nr)]) continue;
        if (grid[key(nc, nr)]) continue;
        // No corner cutting: a diagonal step needs both cells beside it free, or it clips the box between
        // them (Stage 5: desks 0.8 m apart made the clip visible as a walk through a desk corner).
        if (dc !== 0 && dr !== 0 && (grid[key(c + dc, r)] || grid[key(c, r + dr)])) continue;
        const w = worldOf(nc, nr);
        const ng = g[k] + Math.hypot(dc, dr) * CELL;
        if (ng >= g[key(nc, nr)]) continue;
        g[key(nc, nr)] = ng;
        came[key(nc, nr)] = k;
        open.push(ng + Math.hypot(w[0] - goalW[0], w[1] - goalW[1]), key(nc, nr));
      }
    }
  }
  return null;
}

/** Binary min-heap of (priority, value), ties broken by push order. */
class MinHeap {
  private f: number[] = [];
  private seq: number[] = [];
  private v: number[] = [];
  private next = 0;
  get size(): number { return this.v.length; }
  private less(a: number, b: number): boolean { return this.f[a] < this.f[b] || (this.f[a] === this.f[b] && this.seq[a] < this.seq[b]); }
  private swap(a: number, b: number): void {
    [this.f[a], this.f[b]] = [this.f[b], this.f[a]];
    [this.seq[a], this.seq[b]] = [this.seq[b], this.seq[a]];
    [this.v[a], this.v[b]] = [this.v[b], this.v[a]];
  }
  push(f: number, v: number): void {
    this.f.push(f); this.seq.push(this.next++); this.v.push(v);
    let i = this.v.length - 1;
    while (i > 0) { const p = (i - 1) >> 1; if (!this.less(i, p)) break; this.swap(i, p); i = p; }
  }
  pop(): number {
    const top = this.v[0];
    const last = this.v.length - 1;
    this.swap(0, last);
    this.f.pop(); this.seq.pop(); this.v.pop();
    let i = 0;
    for (;;) {
      const l = 2 * i + 1;
      const r = l + 1;
      let m = i;
      if (l < this.v.length && this.less(l, m)) m = l;
      if (r < this.v.length && this.less(r, m)) m = r;
      if (m === i) break;
      this.swap(i, m);
      i = m;
    }
    return top;
  }
}

/** The part of a route between two distances along it. */
export function sliceRoute(route: Route, a: number, b: number): Route {
  const at = (d: number): P2 => { const p = routePoint(route, d); return [p.x, p.z]; };
  return makeRoute([at(a), ...route.points.filter((_, i) => route.cum[i] > a && route.cum[i] < b), at(b)]);
}

/** Position and heading at distance `s` along a route; heading looks ahead so corners are rounded. */
export function routePoint(route: Route, s: number): { x: number; z: number; heading: number } {
  const at = (d: number): P2 => {
    const v = Math.max(0, Math.min(route.length, d));
    let i = 1;
    while (i < route.points.length - 1 && route.cum[i] < v) i++;
    const seg = route.cum[i] - route.cum[i - 1] || 1;
    const u = (v - route.cum[i - 1]) / seg;
    return [route.points[i - 1][0] + (route.points[i][0] - route.points[i - 1][0]) * u, route.points[i - 1][1] + (route.points[i][1] - route.points[i - 1][1]) * u];
  };
  const p = at(s);
  const ahead = at(s + 0.7);
  const back = at(s - 0.05);
  const dx = ahead[0] - back[0];
  const dz = ahead[1] - back[1];
  return { x: p[0], z: p[1], heading: Math.atan2(dx, dz) };
}

/** Spots beside a chair, in seat-local coordinates: where one gets up to, or stands to talk. */
export const EXIT_SPOTS: P2[] = [[-0.85, -0.2], [0.85, -0.2], [0, -1.05]];
/** Conversational distance: a visitor who stood nearer reached into the colleague's face. */
export const VISIT_SPOTS: P2[] = [[1.3, -0.65], [-1.3, -0.65], [1.3, 0], [-1.3, 0]];
/** Straight behind the chair only if nothing else is free: from there no camera can see both faces. */
export const LAST_RESORT_SPOTS: P2[] = [[0, -1.5]];

export function freeSpots(worker: Seated, spots: P2[], boxes: Box[]): P2[] {
  return spots.map(([x, z]) => fromSeat(worker, x, z)).filter(([x, z]) => !blockedAt(x, z, boxes, BODY_RADIUS));
}

export interface Way { route: Route; exit: P2; spot: P2 }

/** The shortest way between any pair of spots; a straight line bounds a route, so most pairs are never searched. */
export function bestRoute(exits: P2[], spots: P2[], boxes: Box[]): Way | null {
  const pairs = exits.flatMap((exit) => spots.map((spot) => ({ exit, spot, crow: Math.hypot(exit[0] - spot[0], exit[1] - spot[1]) })));
  pairs.sort((a, b) => a.crow - b.crow);
  let best: Way | null = null;
  for (const { exit, spot, crow } of pairs) {
    if (best && crow >= best.route.length) break;
    const route = findRoute(exit, spot, boxes);
    if (route && (!best || route.length < best.route.length)) best = { route, exit, spot };
  }
  return best;
}
