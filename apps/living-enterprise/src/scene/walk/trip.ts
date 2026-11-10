/**
 * Going somewhere by itself, pure: following a planned path at an easy pace (auto-walk), and the
 * floor switch: walk to the lift doors on this floor, step into the car, ride inside it (eased,
 * ~1.8 s, in the lift's own shaft, never at the doors through a slab), step out on the target floor.
 * No lift on the floor (the fallback walkable): ride in place and arrive at the target floor's spawn.
 * Every phase is a plain value so the sequence can be tested without a renderer.
 */
import { floorY, type FloorIndex, type Walkable } from "@/engine/levels";
import { shaftOf } from "../packets/route";
import { findWalkPath, type P2 } from "./path";
import { angleDiff, easeInOut, pushOut, WALK_SPEED } from "./physics";

export const AUTO_SPEED = WALK_SPEED * 1.15;
export const RIDE_S = 1.8;
/** Turning while auto-walking, rad/s (the view turns ahead of the corner, like a person's head). */
const AUTO_TURN = 3.2;

export interface PathWalk { path: P2[]; cum: number[]; s: number; done: boolean }

export function pathWalk(path: P2[]): PathWalk {
  const cum = [0];
  for (let i = 1; i < path.length; i++) cum.push(cum[i - 1] + Math.hypot(path[i][0] - path[i - 1][0], path[i][1] - path[i - 1][1]));
  return { path, cum, s: 0, done: path.length < 2 || cum[cum.length - 1] < 1e-3 };
}

function at(w: PathWalk, d: number): P2 {
  const total = w.cum[w.cum.length - 1];
  const v = Math.max(0, Math.min(total, d));
  let i = 1;
  while (i < w.path.length - 1 && w.cum[i] < v) i++;
  const seg = w.cum[i] - w.cum[i - 1] || 1;
  const u = (v - w.cum[i - 1]) / seg;
  const a = w.path[i - 1];
  const b = w.path[i];
  return [a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u];
}

/** Advances along the path; returns the plan position and the heading looking a little ahead. */
export function advancePath(w: PathWalk, dt: number, speed = AUTO_SPEED): { x: number; z: number; heading: number } {
  const total = w.cum[w.cum.length - 1] ?? 0;
  w.s = Math.min(total, w.s + speed * dt);
  if (w.s >= total) w.done = true;
  const p = at(w, w.s);
  const ahead = at(w, w.s + 0.8);
  const back = at(w, w.s - 0.05);
  const heading = Math.hypot(ahead[0] - back[0], ahead[1] - back[1]) > 1e-4 ? Math.atan2(ahead[0] - back[0], ahead[1] - back[1]) : NaN;
  return { x: p[0], z: p[1], heading };
}

/** Turns `yaw` towards `goal` at a capped rate. */
export function turnTowards(yaw: number, goal: number, dt: number, rate = AUTO_TURN): number {
  if (Number.isNaN(goal)) return yaw;
  const d = angleDiff(goal, yaw);
  const step = rate * dt;
  return Math.abs(d) <= step ? goal : yaw + Math.sign(d) * step;
}

export type TripPhase = "to-lift" | "ride" | "done";

export interface Trip {
  from: FloorIndex;
  to: FloorIndex;
  phase: TripPhase;
  walk: PathWalk | null;
  /** Seconds into the ride (boarding, the vertical run, stepping out). */
  ride: number;
  /** Where the lift is on the floor one leaves and where one steps out on the target floor. */
  liftAt: P2;
  /** Inside the car: the vertical run happens here (the lift's own shaft), not at the doors. */
  car: P2;
  /** Seconds to step into the car and, at the other end, out of it. */
  board: number;
  alight: number;
  /** Facing out of the car, towards the doors one steps out of. */
  carYaw: number;
  arrive: { x: number; z: number; yaw: number };
}

/** Stepping into or out of the car, m/s, and at most this long. */
const STEP_SPEED = 1.3;
const STEP_MAX_S = 0.9;
const stepTime = (a: P2, b: P2) => Math.min(STEP_MAX_S, Math.hypot(b[0] - a[0], b[1] - a[1]) / STEP_SPEED);

/** Total time of the ride phase (boarding, run, stepping out). */
export const rideTime = (t: Trip) => t.board + RIDE_S + t.alight;

function liftOn(w: Walkable, floor: FloorIndex): P2 | null {
  const ps = w.portals().filter((p) => p.floor === floor);
  const p = ps.find((x) => x.kind === "lift") ?? ps[0];
  return p ? [p.x, p.z] : null;
}

/** Plans the switch from where the walker stands. Same floor: a trip that is already done. */
export function planTrip(w: Walkable, from: FloorIndex, to: FloorIndex, here: P2): Trip {
  const lift = liftOn(w, from);
  const path = lift ? findWalkPath(w, from, here, lift) : null;
  const target = liftOn(w, to);
  const spawn = w.spawn(to);
  const arriveAt = target ? pushOut(target[0], target[1], w.bounds(to), w.obstacles(to)) : { x: spawn.x, z: spawn.z };
  // Step out the way the building says one arrives (out of the car, into the floor).
  const arrive = { x: arriveAt.x, z: arriveAt.z, yaw: spawn.yaw };
  const walk = path ? pathWalk(path) : null;
  const liftAt: P2 = path ? path[path.length - 1] : here;
  // The car is the obstacle the doors face (the same shaft the packets ride: packets/route.ts shaftOf).
  const shaft = lift ? shaftOf(w, from) : null;
  const car: P2 = shaft ? [shaft.core[0], shaft.core[1]] : liftAt;
  return {
    from, to,
    phase: from === to ? "done" : walk && !walk.done ? "to-lift" : "ride",
    walk,
    ride: 0,
    liftAt,
    car,
    board: stepTime(liftAt, car),
    alight: stepTime(car, [arrive.x, arrive.z]),
    carYaw: Math.hypot(liftAt[0] - car[0], liftAt[1] - car[1]) > 1e-3 ? Math.atan2(liftAt[0] - car[0], liftAt[1] - car[1]) : arrive.yaw,
    arrive,
  };
}

/** One frame of a trip: where the eye's plan position, floor height and heading are. Mutates `t`. */
export function advanceTrip(t: Trip, dt: number, yaw: number, reduced: boolean): { x: number; z: number; floorY: number; yaw: number } {
  if (t.phase === "to-lift" && t.walk) {
    const p = advancePath(t.walk, dt);
    if (t.walk.done) t.phase = "ride";
    return { x: p.x, z: p.z, floorY: floorY(t.from), yaw: turnTowards(yaw, p.heading, dt) };
  }
  if (t.phase === "ride") {
    t.ride += dt;
    const total = rideTime(t);
    const r = reduced ? total : t.ride;
    if (r >= total) t.phase = "done";
    // Into the car, turning to face its doors.
    if (r < t.board) {
      const u = easeInOut(r / t.board);
      return { x: t.liftAt[0] + (t.car[0] - t.liftAt[0]) * u, z: t.liftAt[1] + (t.car[1] - t.liftAt[1]) * u, floorY: floorY(t.from), yaw: turnTowards(yaw, t.carYaw, dt, 3) };
    }
    // The run, inside the car's own shaft.
    if (r < t.board + RIDE_S) {
      const u = easeInOut((r - t.board) / RIDE_S);
      return { x: t.car[0], z: t.car[1], floorY: floorY(t.from) + (floorY(t.to) - floorY(t.from)) * u, yaw: turnTowards(yaw, t.carYaw, dt, 3) };
    }
    // Out onto the floor, facing the way the building says one arrives.
    const u = t.alight > 0 ? easeInOut(Math.min(1, (r - t.board - RIDE_S) / t.alight)) : 1;
    return { x: t.car[0] + (t.arrive.x - t.car[0]) * u, z: t.car[1] + (t.arrive.z - t.car[1]) * u, floorY: floorY(t.to), yaw: turnTowards(yaw, t.arrive.yaw, dt, 1.4) };
  }
  return { x: t.arrive.x, z: t.arrive.z, floorY: floorY(t.to), yaw };
}
