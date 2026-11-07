/**
 * The camera's glides in walk mode, pure: in from the orbit pose down to the walker's eyes (~1.2 s,
 * eased), back out to the executive overview, and the short glides of an interaction (over a
 * colleague's shoulder onto their monitor and back). A fly between the building and the orbit pose
 * curves through a point in front of the glazing at the walker's floor height, so it comes in through
 * the glass of that floor and never through a slab. The look direction turns smoothly (normalised
 * lerp of the two view directions), never through the floor.
 */
import type { Vec3 } from "@/domain/types";
import { easeInOut } from "./physics";

export interface Pose3 { position: Vec3; target: Vec3 }

/** Orbit ⇄ eyes. */
export const FLY_S = 1.2;
/** An interaction's glide (onto a monitor, after a packet). */
export const GLIDE_S = 0.75;
/** The bend point sits this far in front of the glazing. */
const FRONT_OUT_M = 6;

export interface Flight {
  from: Pose3;
  to: Pose3;
  /** Quadratic bend point; null = straight. */
  via: Vec3 | null;
  t: number;
  dur: number;
}

/** A glide; `reduced` makes it land at once. */
export function flight(from: Pose3, to: Pose3, dur: number, reduced: boolean, via: Vec3 | null = null): Flight {
  return { from, to, via, t: 0, dur: reduced ? 0 : dur };
}

/**
 * Orbit ⇄ eyes, bent through the front of the building at the eye's height. `front` = the floor's
 * front wall (bounds.maxZ); `eye` = the end that is inside the building.
 */
export function buildingFlight(from: Pose3, to: Pose3, eye: Vec3, front: number, reduced: boolean): Flight {
  const via: Vec3 = [eye[0], eye[1] + 0.5, front + FRONT_OUT_M];
  return flight(from, to, FLY_S, reduced, via);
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

/** Advances by dt and writes the pose into `out`. */
export function stepFlight(f: Flight, dt: number, out: Pose3): Pose3 {
  f.t = Math.min(f.dur, f.t + dt);
  const u = f.dur <= 0 ? 1 : easeInOut(f.t / f.dur);
  const a = f.from.position;
  const b = f.to.position;
  for (let i = 0; i < 3; i++) {
    out.position[i] = f.via
      ? (1 - u) * (1 - u) * a[i] + 2 * u * (1 - u) * f.via[i] + u * u * b[i]
      : a[i] + (b[i] - a[i]) * u;
  }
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
