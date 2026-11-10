/**
 * The way a work packet goes: out of the sender's monitor, along the aisles (the same route planner
 * people walk with, floorplan.ts `bestRoute`, so it never cuts through a desk, a column or the
 * meeting room), and into the receiver's monitor. Plan view plus a travelling height; cached per
 * floor (obstacle array) and pair, and planned ahead in idle time (`warmPacketRoutes`), never in a
 * frame. When no aisle route exists the packet goes straight and the route says so (`direct`):
 * degraded, visible, never silently wrong.
 *
 * Between floors (Stage 6B, three floors): along the sender's aisles to the building's vertical shaft
 * (the atrium, else the lift shaft: the one place with no slab in the way), up or down through it at
 * travelling height, then along the receiver's aisles. Such a route carries a height per plan point
 * (`ys`); its lengths count the vertical run, so the packet rises at the same pace it travels.
 */
import type { Vec3 } from "@/domain/types";
import { floorOf, floorY, walkable, type FloorIndex, type Walkable } from "@/engine/levels";
import type { AppState } from "@/engine/store";
// The building registers its walkable (floors, lift) on load: walk mode and packets between floors read it.
import "../building/walkable";
import { workerAnchor } from "../anchors";
import { obstaclesNow, obstaclesOn } from "../cameraShots";
import { bestRoute, EXIT_SPOTS, freeSpots, LAST_RESORT_SPOTS, VISIT_SPOTS, type Box, type P2 } from "../floorplan";
import { isHuman, peopleOf, type Person } from "../people";
import { podsOf } from "../pods";

/** Travelling height: just over a seated head and the monitors, under a standing one's eyes. */
export const PACKET_Y = 1.5;
/** With no aisle route (a desk boxed in), the packet flies straight but over the partitions and heads, never through them. */
export const DIRECT_Y = 2.3;

export interface PacketRoute {
  /** Plan-view polyline: sender's monitor, the aisle waypoints, receiver's monitor. */
  plan: P2[];
  /** Cumulative length at each plan point. */
  cum: number[];
  length: number;
  /** Where the packet leaves from and docks into (monitor centres, world). */
  from: Vec3;
  to: Vec3;
  /** Distance along the plan where the aisle part starts and ends (the floor trace is drawn there). */
  aisle: [number, number];
  /** No aisle route was found: the packet goes straight, at DIRECT_Y. */
  direct: boolean;
  /** Travelling height for this route (at its start, for a route between floors). */
  cruiseY: number;
  /** Between floors only: the travelling height at each plan point (the shaft is two points, one per floor). */
  ys: number[] | null;
  /** Where the route rises or falls (plan point), between floors only. */
  shaft: P2 | null;
}

function build(plan: P2[], from: Vec3, to: Vec3, direct: boolean, ys: number[] | null = null, shaft: P2 | null = null): PacketRoute {
  const cum = [0];
  for (let i = 1; i < plan.length; i++) {
    const dy = ys ? ys[i] - ys[i - 1] : 0;
    cum.push(cum[i - 1] + Math.hypot(plan[i][0] - plan[i - 1][0], dy, plan[i][1] - plan[i - 1][1]));
  }
  const length = cum[cum.length - 1];
  const aisle: [number, number] = direct || plan.length < 4 ? [0, length] : [cum[1], cum[plan.length - 2]];
  const base = floorY(floorOf(from[1]));
  return { plan, cum, length, from, to, aisle, direct, cruiseY: base + (direct ? DIRECT_Y : PACKET_Y), ys, shaft };
}

/** Obstacles per floor; a single array is every floor's (one-floor rosters and older callers). */
export type FloorBoxes = Box[] | ((floor: FloorIndex) => Box[]);
const boxesOn = (b: FloorBoxes, f: FloorIndex): Box[] => (typeof b === "function" ? b(f) : b);
const floorOfPerson = (p: Person): FloorIndex => floorOf(p.workstation.position[1] ?? 0);

/** The lift car is the obstacle the lift doors face, within this of the doors. */
const CAR_NEAR_M = 1.2;

export interface Shaft {
  /** Where one stands to use it (walkable): the aisle legs end and start here. */
  door: P2;
  /** The vertical run: inside the lift's glass shaft (it runs through every slab), else the door itself. */
  core: P2;
}

/**
 * Where packets change floors: the building's lift (a glass shaft through every slab, Stage 6B), read
 * from the walkable contract. The door is the lift portal; the core is the centre of the obstacle the
 * door faces (the car). A building with an `atrium(floor)` names its void instead. Null when the
 * building has no way between floors.
 */
export function shaftOf(w: Walkable, floor: FloorIndex): Shaft | null {
  const here = w.portals().filter((p) => p.floor === floor);
  const p = here.find((x) => x.kind === "lift") ?? here[0];
  const atrium = (w as Walkable & { atrium?: (f: FloorIndex) => { x: number; z: number } | null }).atrium?.(floor);
  if (atrium) return { door: p ? [p.x, p.z] : [atrium.x, atrium.z], core: [atrium.x, atrium.z] };
  if (!p) return null;
  let core: P2 = [p.x, p.z];
  let best = CAR_NEAR_M;
  for (const r of w.obstacles(floor)) {
    const dx = Math.max(r.minX - p.x, 0, p.x - r.maxX);
    const dz = Math.max(r.minZ - p.z, 0, p.z - r.maxZ);
    const d = Math.hypot(dx, dz);
    if (d < best) { best = d; core = [(r.minX + r.maxX) / 2, (r.minZ + r.maxZ) / 2]; }
  }
  return { door: [p.x, p.z], core };
}

/** Sender's monitor → aisles → receiver's monitor. Pure; deterministic for the same floor and pair. */
export function computePacketRoute(sender: Person, receiver: Person, boxes: FloorBoxes, w: Walkable = walkable()): PacketRoute {
  const from = workerAnchor(sender).screen;
  const to = workerAnchor(receiver).screen;
  const a: P2 = [from[0], from[2]];
  const b: P2 = [to[0], to[2]];
  const fa = floorOfPerson(sender);
  const fb = floorOfPerson(receiver);
  if (fa !== fb) return crossFloor(sender, receiver, fa, fb, boxes, w);
  const bx = boxesOn(boxes, fa);
  const exits = freeSpots(sender, EXIT_SPOTS, bx);
  const way = bestRoute(exits, freeSpots(receiver, VISIT_SPOTS, bx), bx) ?? bestRoute(exits, freeSpots(receiver, LAST_RESORT_SPOTS, bx), bx);
  if (!way) return build([a, b], from, to, true);
  return build([a, ...way.route.points.map((p): P2 => [p[0], p[1]]), b], from, to, false);
}

const pts = (way: { route: { points: P2[] } }): P2[] => way.route.points.map((p): P2 => [p[0], p[1]]);

/** Sender's aisles → the lift doors → into the shaft, up or down → out at the doors → the receiver's aisles. No aisle on a floor: that leg goes straight, flagged direct. */
function crossFloor(sender: Person, receiver: Person, fa: FloorIndex, fb: FloorIndex, boxes: FloorBoxes, w: Walkable): PacketRoute {
  const from = workerAnchor(sender).screen;
  const to = workerAnchor(receiver).screen;
  const a: P2 = [from[0], from[2]];
  const b: P2 = [to[0], to[2]];
  const sa = shaftOf(w, fa);
  const sb = shaftOf(w, fb) ?? sa;
  if (!sa || !sb) return build([a, b], from, to, true, [floorY(fa) + DIRECT_Y, floorY(fb) + DIRECT_Y]);
  const bxA = boxesOn(boxes, fa);
  const bxB = boxesOn(boxes, fb);
  const legA = bestRoute(freeSpots(sender, EXIT_SPOTS, bxA), [sa.door], bxA);
  const legB = bestRoute([sb.door], freeSpots(receiver, VISIT_SPOTS, bxB), bxB) ?? bestRoute([sb.door], freeSpots(receiver, LAST_RESORT_SPOTS, bxB), bxB);
  // A leg with no aisle goes straight, over the partitions and heads (as a direct route on one floor).
  const ya = floorY(fa) + (legA ? PACKET_Y : DIRECT_Y);
  const yb = floorY(fb) + (legB ? PACKET_Y : DIRECT_Y);
  const planA: P2[] = legA ? pts(legA) : [];
  const planB: P2[] = legB ? pts(legB) : [];
  const same = (p: P2 | undefined, q: P2) => !!p && p[0] === q[0] && p[1] === q[1];
  if (!same(planA[planA.length - 1], sa.door)) planA.push(sa.door);
  if (!same(planB[0], sb.door)) planB.unshift(sb.door);
  // Into the shaft, the vertical run (the core twice, once per floor), and out again.
  const plan = [a, ...planA, sa.core, sb.core, ...planB, b];
  const ys = [ya, ...planA.map(() => ya), ya, yb, ...planB.map(() => yb), yb];
  return build(plan, from, to, !legA || !legB, ys, sa.core);
}

/** Travelling height at distance `d` along a route. */
export function cruiseAt(route: PacketRoute, d: number): number {
  const ys = route.ys;
  if (!ys) return route.cruiseY;
  const s = Math.min(route.length, Math.max(0, d));
  let i = 1;
  while (i < route.plan.length - 1 && route.cum[i] < s) i++;
  const seg = route.cum[i] - route.cum[i - 1] || 1;
  return ys[i - 1] + (ys[i] - ys[i - 1]) * ((s - route.cum[i - 1]) / seg);
}

const cache = new WeakMap<Box[], Map<string, PacketRoute>>();

/** Planned in the frame loop because the warm-up had not reached the pair yet (DEV lane reads it): should stay 0. */
export const routeStats = { warmed: 0, inFrame: 0 };

/** The cached route for a pair on this floor (the obstacle array is per roster: cameraShots.obstaclesNow). */
export function packetRoute(sender: Person, receiver: Person, boxes: Box[], perFloor?: (floor: FloorIndex) => Box[]): PacketRoute {
  let byPair = cache.get(boxes);
  if (!byPair) { byPair = new Map(); cache.set(boxes, byPair); }
  const key = `${sender.id}>${receiver.id}`;
  let hit = byPair.get(key);
  if (!hit) { hit = computePacketRoute(sender, receiver, perFloor ?? boxes); byPair.set(key, hit); routeStats.inFrame++; }
  return hit;
}

type RosterState = Pick<AppState, "workers" | "humans" | "departments" | "missions">;

/**
 * Every pair a packet can travel between: each scripted handoff sent by a digital worker (all missions,
 * in script order), then every ordered pair inside a pod (background traffic stays in its pod,
 * src/engine/ambient.ts). Mission pairs first, so they are ready soonest.
 */
export function routePairs(s: RosterState): [Person, Person][] {
  const people = peopleOf(s);
  const byId = new Map(people.map((p) => [p.id, p]));
  const seen = new Set<string>();
  const out: [Person, Person][] = [];
  const add = (a: Person | undefined, b: Person | undefined) => {
    if (!a || !b || a === b || isHuman(a)) return;
    const k = `${a.id}>${b.id}`;
    if (seen.has(k)) return;
    seen.add(k);
    out.push([a, b]);
  };
  for (const m of s.missions) for (const e of m.events) if (e.type === "handoff") add(byId.get(e.from), byId.get(e.to));
  for (const pod of podsOf(s)) for (const a of pod.members) for (const b of pod.members) add(a, b);
  return out;
}

export interface WarmOptions {
  /** Main-thread time one chunk may take. */
  budgetMs?: number;
  /** How the next chunk is scheduled (idle callback in the browser; tests run it inline). */
  schedule?: (fn: () => void) => void;
}

function idle(fn: () => void): void {
  if (typeof window !== "undefined" && "requestIdleCallback" in window) window.requestIdleCallback(() => fn(), { timeout: 500 });
  else setTimeout(fn, 0);
}

/**
 * Plans every route in `routePairs` ahead of need, in short chunks off the frame loop, so the first
 * packet between two colleagues never stalls a frame on A* (Stage 5 review). Resolves with the number of
 * pairs planned; `cancel` (the layer unmounting) stops it.
 */
export function warmPacketRoutes(s: RosterState, opts: WarmOptions = {}, cancelled: () => boolean = () => false): Promise<number> {
  const { budgetMs = 6, schedule = idle } = opts;
  const pairs = routePairs(s);
  const boxes = obstaclesNow(s);
  const perFloor = (f: FloorIndex) => obstaclesOn(s, f);
  let byPair = cache.get(boxes);
  if (!byPair) { byPair = new Map(); cache.set(boxes, byPair); }
  const map = byPair;
  let i = 0;
  return new Promise((resolve) => {
    const chunk = () => {
      if (cancelled()) { resolve(i); return; }
      const t0 = performance.now();
      while (i < pairs.length && performance.now() - t0 < budgetMs) {
        const [a, b] = pairs[i++];
        const k = `${a.id}>${b.id}`;
        if (!map.has(k)) { map.set(k, computePacketRoute(a, b, perFloor)); routeStats.warmed++; }
      }
      if (i < pairs.length) schedule(chunk);
      else resolve(i);
    };
    schedule(chunk);
  });
}

/** Plan position at fraction `u` (0..1) of the route, written into `out` (no allocation). */
export function planAt(route: PacketRoute, u: number, out: { x: number; z: number }): { x: number; z: number } {
  const s = Math.min(route.length, Math.max(0, u * route.length));
  let i = 1;
  while (i < route.plan.length - 1 && route.cum[i] < s) i++;
  const seg = route.cum[i] - route.cum[i - 1] || 1;
  const k = (s - route.cum[i - 1]) / seg;
  const p = route.plan[i - 1];
  const q = route.plan[i];
  out.x = p[0] + (q[0] - p[0]) * k;
  out.z = p[1] + (q[1] - p[1]) * k;
  return out;
}

/**
 * World position of a packet: rising out of the sender's monitor (`lift` 0 → 1), along the route at
 * travelling height, then sinking into the receiver's monitor (`dock` 0 → 1). Writes into `out`.
 */
export function packetPoint(route: PacketRoute, u: number, lift: number, dock: number, out: { x: number; y: number; z: number }): { x: number; y: number; z: number } {
  planAt(route, u, out as { x: number; z: number });
  const cruise = route.ys ? cruiseAt(route, u * route.length) : route.cruiseY;
  const y = route.from[1] + (cruise - route.from[1]) * lift;
  out.y = dock > 0 ? cruise + (route.to[1] - cruise) * dock : y;
  return out;
}
