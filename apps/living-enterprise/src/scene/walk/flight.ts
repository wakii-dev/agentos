/**
 * The camera's glides in walk mode, pure: in from the orbit pose down to the walker's eyes (~1.2 s,
 * eased), back out to the executive overview, and the short glides of an interaction (over a
 * colleague's shoulder onto their monitor and back).
 *
 * A fly between the orbit pose and the walker's eyes never passes through a slab (Stage 6B: the
 * building is drawn, and the default view is inside floor 2). The end inside the building leaves or
 * enters it level, through the front glazing of its own storey; the height change happens outside, in
 * front of the facade; an outside end behind or beside the building goes over the roof. The corners
 * are rounded, always outside the plate. The look direction turns smoothly (normalised lerp of the
 * two view directions), never through the floor.
 */
import type { Vec3 } from "@/domain/types";
import { BUILDING_HEIGHT, FLOOR_COUNT, FLOOR_HEIGHT, SLAB_T, type FloorIndex } from "@/engine/levels";
import type { Footprint } from "./crane";
import { easeInOut } from "./physics";

export interface Pose3 { position: Vec3; target: Vec3 }

/** Orbit ⇄ eyes. */
export const FLY_S = 1.2;
/** An interaction's glide (onto a monitor, after a packet). */
export const GLIDE_S = 0.75;
/** The level leg in or out of the building turns this far in front of the glazing. */
export const FRONT_OUT_M = 4;
/** Corners are rounded within this distance of the waypoint (less than FRONT_OUT_M: the curve stays outside). */
const ROUND_M = 2.5;
const ROUND_STEPS = 8;
/** Over the roof: this far above it. */
const ROOF_CLEAR_M = 2.5;

export interface Flight {
  from: Pose3;
  to: Pose3;
  /** The camera's path, from `from.position` to `to.position` (corners already rounded). */
  pts: Vec3[];
  /** Cumulative length along `pts`. */
  cum: number[];
  t: number;
  dur: number;
}

/**
 * The storey a camera height is in: from just under a floor's slab (its underside is the ceiling of
 * the storey below) up to just under the next one. The building draws this storey in full, the ones
 * below as a shell, the ones above not at all (walk mode reports it as the floor in view).
 */
export function storeyOf(y: number): FloorIndex {
  const k = Math.floor((y + SLAB_T) / FLOOR_HEIGHT);
  return Math.max(0, Math.min(FLOOR_COUNT - 1, k)) as FloorIndex;
}

const insidePlan = (p: Vec3, f: Footprint) => p[0] > f.minX && p[0] < f.maxX && p[2] > f.minZ && p[2] < f.maxZ;

/** Does the plan segment a → b pass over the footprint (slab test on x/z only)? */
function crossesPlan(a: Vec3, b: Vec3, f: Footprint): boolean {
  const n = Math.max(2, Math.ceil(Math.hypot(b[0] - a[0], b[2] - a[2]) / 0.5));
  for (let i = 1; i < n; i++) {
    const u = i / n;
    if (insidePlan([a[0] + (b[0] - a[0]) * u, 0, a[2] + (b[2] - a[2]) * u], f)) return true;
  }
  return false;
}

/**
 * Waypoints between two camera positions so that no leg crosses a slab: [] when both are inside on
 * the same storey (or both outside and clear of the building).
 */
export function flyVia(a: Vec3, b: Vec3, f: Footprint): Vec3[] {
  const aIn = insidePlan(a, f);
  const bIn = insidePlan(b, f);
  if (aIn && bIn && storeyOf(a[1]) === storeyOf(b[1])) return [];
  const roof = BUILDING_HEIGHT + ROOF_CLEAR_M;
  const front = (p: Vec3): Vec3 => [p[0], p[1], f.maxZ + FRONT_OUT_M];
  // An outside end reaches the front waypoint directly, or over the roof when the building is in the way.
  const reach = (o: Vec3, w: Vec3): Vec3[] => {
    if (!crossesPlan(o, w, f)) return [];
    const h = Math.max(o[1], roof);
    return [[o[0], h, o[2]], [w[0], h, w[2]]];
  };
  if (aIn && bIn) return [front(a), front(b)];
  if (aIn) { const w = front(a); return [w, ...reach(b, w).reverse()]; }
  if (bIn) { const w = front(b); return [...reach(a, w), w]; }
  return reach(a, b);
}

const sub = (a: Vec3, b: Vec3): Vec3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const len = (v: Vec3) => Math.hypot(v[0], v[1], v[2]);

/** The polyline a → via → b with each corner replaced by a short quadratic curve. */
function roundedPath(a: Vec3, via: readonly Vec3[], b: Vec3): Vec3[] {
  const raw = [a, ...via, b];
  const out: Vec3[] = [[...a]];
  for (let i = 1; i < raw.length - 1; i++) {
    const p = raw[i];
    const dIn = sub(p, raw[i - 1]);
    const dOut = sub(raw[i + 1], p);
    const lIn = len(dIn);
    const lOut = len(dOut);
    if (lIn < 1e-6 || lOut < 1e-6) continue;
    const r = Math.min(ROUND_M, lIn * 0.45, lOut * 0.45);
    const p0: Vec3 = [p[0] - (dIn[0] / lIn) * r, p[1] - (dIn[1] / lIn) * r, p[2] - (dIn[2] / lIn) * r];
    const p2: Vec3 = [p[0] + (dOut[0] / lOut) * r, p[1] + (dOut[1] / lOut) * r, p[2] + (dOut[2] / lOut) * r];
    for (let k = 0; k <= ROUND_STEPS; k++) {
      const u = k / ROUND_STEPS;
      const w0 = (1 - u) * (1 - u);
      const w1 = 2 * u * (1 - u);
      const w2 = u * u;
      out.push([w0 * p0[0] + w1 * p[0] + w2 * p2[0], w0 * p0[1] + w1 * p[1] + w2 * p2[1], w0 * p0[2] + w1 * p[2] + w2 * p2[2]]);
    }
  }
  out.push([...b]);
  return out;
}

/** A glide along a → via → b; `reduced` makes it land at once. */
export function flight(from: Pose3, to: Pose3, dur: number, reduced: boolean, via: readonly Vec3[] = []): Flight {
  const pts = roundedPath(from.position, via, to.position);
  const cum = [0];
  for (let i = 1; i < pts.length; i++) cum.push(cum[i - 1] + len(sub(pts[i], pts[i - 1])));
  return { from, to, pts, cum, t: 0, dur: reduced ? 0 : dur };
}

/** Orbit ⇄ eyes, through the glazing of the inside end's storey, never through a slab. */
export function buildingFlight(from: Pose3, to: Pose3, f: Footprint, reduced: boolean): Flight {
  return flight(from, to, FLY_S, reduced, flyVia(from.position, to.position, f));
}

export const flightDone = (f: Flight) => f.t >= f.dur;

const _a: Vec3 = [0, 0, 0];
const _b: Vec3 = [0, 0, 0];

function dirOf(p: Pose3, out: Vec3): Vec3 {
  const dx = p.target[0] - p.position[0];
  const dy = p.target[1] - p.position[1];
  const dz = p.target[2] - p.position[2];
  const l = Math.hypot(dx, dy, dz) || 1;
  out[0] = dx / l; out[1] = dy / l; out[2] = dz / l;
  return out;
}

/** The point at fraction `u` of the path's length, into `out`. */
function along(f: Flight, u: number, out: Vec3): void {
  const total = f.cum[f.cum.length - 1];
  const d = u * total;
  let i = 1;
  while (i < f.cum.length - 1 && f.cum[i] < d) i++;
  const a = f.pts[i - 1];
  const b = f.pts[i];
  const seg = f.cum[i] - f.cum[i - 1];
  const k = seg > 1e-9 ? Math.min(1, Math.max(0, (d - f.cum[i - 1]) / seg)) : 1;
  for (let j = 0; j < 3; j++) out[j] = a[j] + (b[j] - a[j]) * k;
}

/** Advances by dt and writes the pose into `out`. */
export function stepFlight(f: Flight, dt: number, out: Pose3): Pose3 {
  f.t = Math.min(f.dur, f.t + dt);
  const u = f.dur <= 0 ? 1 : easeInOut(f.t / f.dur);
  if (u >= 1) for (let i = 0; i < 3; i++) out.position[i] = f.to.position[i];
  else along(f, u, out.position);
  const da = dirOf(f.from, _a);
  const db = dirOf(f.to, _b);
  let dx = da[0] + (db[0] - da[0]) * u;
  let dy = da[1] + (db[1] - da[1]) * u;
  let dz = da[2] + (db[2] - da[2]) * u;
  const l = Math.hypot(dx, dy, dz);
  // Opposite directions: turn round sideways rather than through a zero vector.
  if (l < 1e-3) { dx = -da[2]; dy = 0; dz = da[0]; }
  const k = 5 / (l < 1e-3 ? 1 : l);
  out.target[0] = out.position[0] + dx * k;
  out.target[1] = out.position[1] + dy * k;
  out.target[2] = out.position[2] + dz * k;
  return out;
}

/** The pose looking along yaw / pitch from an eye point. */
export function eyePose(x: number, y: number, z: number, yaw: number, pitch: number, out: Pose3 = { position: [0, 0, 0], target: [0, 0, 0] }): Pose3 {
  const c = Math.cos(pitch);
  out.position[0] = x; out.position[1] = y; out.position[2] = z;
  out.target[0] = x + Math.sin(yaw) * c * 5;
  out.target[1] = y + Math.sin(pitch) * 5;
  out.target[2] = z + Math.cos(yaw) * c * 5;
  return out;
}

/** Heading and pitch of a pose's view (to hand a glide back to the walker without a jump). */
export function yawPitchOf(p: Pose3): { yaw: number; pitch: number } {
  const dx = p.target[0] - p.position[0];
  const dy = p.target[1] - p.position[1];
  const dz = p.target[2] - p.position[2];
  return { yaw: Math.atan2(dx, dz), pitch: Math.atan2(dy, Math.hypot(dx, dz)) };
}

export const clonePose = (p: Pose3): Pose3 => ({ position: [...p.position], target: [...p.target] });
