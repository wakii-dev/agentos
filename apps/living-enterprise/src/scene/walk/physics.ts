/**
 * Walking, pure: velocity with eased acceleration and braking, capped speeds, collision that slides
 * along walls (axis-separated, sub-stepped so a fast step never tunnels through a thin partition),
 * and a subtle head bob. Plan view in scene metres; forward for a heading `yaw` is (sin yaw, cos yaw)
 * like every person in the scene; +yaw turns left.
 */
import type { FloorRect } from "@/engine/levels";

/** The walker keeps this far from anything (half a shoulder width). */
export const WALK_RADIUS = 0.3;
/** Eye height over the floor's walking surface. */
export const EYE_HEIGHT = 1.65;
/** Walking pace, and with Shift. */
export const WALK_SPEED = 1.6;
export const RUN_SPEED = 3.2;
/** Turning with the keys or the pad, rad/s. */
export const TURN_RATE = 1.9;
/** How quickly the velocity reaches the asked speed (1/s), and how quickly it brakes. */
export const ACCEL = 7;
export const BRAKE = 10;
/** Pitch limits for looking up and down. */
export const PITCH_MAX = 1.2;
/** Head bob: amplitude (m) at walking pace and steps per metre. */
export const BOB_AMP = 0.028;
const BOB_PER_M = 1.9;

export interface Body {
  x: number;
  z: number;
  vx: number;
  vz: number;
  yaw: number;
  pitch: number;
  /** Turning speed (rad/s): eased like the walking speed, so a turn starts and stops softly. */
  wv: number;
  /** Distance walked, for the head bob's phase. */
  walked: number;
}

/** Movement intent in the walker's own frame: forward/strafe in −1..1, turn in −1..1 (+ = left). */
export interface Intent {
  forward: number;
  strafe: number;
  turn: number;
  run: boolean;
}

export const NO_INTENT: Intent = { forward: 0, strafe: 0, turn: 0, run: false };

export function newBody(x: number, z: number, yaw: number): Body {
  return { x, z, vx: 0, vz: 0, yaw, pitch: 0, wv: 0, walked: 0 };
}

/** The point is inside a rect grown by r. */
export function insideRect(x: number, z: number, b: FloorRect, r: number): boolean {
  return x > b.minX - r && x < b.maxX + r && z > b.minZ - r && z < b.maxZ + r;
}

export function blocked(x: number, z: number, bounds: FloorRect, obstacles: readonly FloorRect[], r = WALK_RADIUS): boolean {
  if (x < bounds.minX + r || x > bounds.maxX - r || z < bounds.minZ + r || z > bounds.maxZ - r) return true;
  for (const o of obstacles) if (insideRect(x, z, o, r)) return true;
  return false;
}

/** Moves (x, z) by (dx, dz), sliding along whatever it meets. Returns the new position and whether it hit. */
export function collide(x: number, z: number, dx: number, dz: number, bounds: FloorRect, obstacles: readonly FloorRect[], r = WALK_RADIUS): { x: number; z: number; hit: boolean } {
  const steps = Math.max(1, Math.ceil(Math.hypot(dx, dz) / (r * 0.5)));
  const sx = dx / steps;
  const sz = dz / steps;
  let hit = false;
  for (let i = 0; i < steps; i++) {
    if (sx !== 0) { if (!blocked(x + sx, z, bounds, obstacles, r)) x += sx; else hit = true; }
    if (sz !== 0) { if (!blocked(x, z + sz, bounds, obstacles, r)) z += sz; else hit = true; }
  }
  return { x, z, hit };
}

/** Out of an obstacle (a spawn on a sofa): the nearest free spot on a growing ring, or the point itself. */
export function pushOut(x: number, z: number, bounds: FloorRect, obstacles: readonly FloorRect[], r = WALK_RADIUS): { x: number; z: number } {
  if (!blocked(x, z, bounds, obstacles, r)) return { x, z };
  for (let ring = 0.2; ring <= 6; ring += 0.2) {
    for (let k = 0; k < 16; k++) {
      const a = (k / 16) * Math.PI * 2;
      const px = x + Math.sin(a) * ring;
      const pz = z + Math.cos(a) * ring;
      if (!blocked(px, pz, bounds, obstacles, r)) return { x: px, z: pz };
    }
  }
  return { x, z };
}

const approach = (v: number, goal: number, rate: number, dt: number) => v + (goal - v) * Math.min(1, rate * dt);

/** One frame of walking: turn, ease the velocity towards the intent, cap it, move with collision. Mutates `b`. */
export function stepBody(b: Body, intent: Intent, dt: number, bounds: FloorRect, obstacles: readonly FloorRect[]): { hit: boolean } {
  b.wv = approach(b.wv, intent.turn * TURN_RATE, intent.turn !== 0 ? ACCEL : BRAKE, dt);
  if (intent.turn === 0 && Math.abs(b.wv) < 0.01) b.wv = 0;
  b.yaw += b.wv * dt;
  const cap = intent.run ? RUN_SPEED : WALK_SPEED;
  let f = intent.forward;
  let s = intent.strafe;
  const len = Math.hypot(f, s);
  if (len > 1) { f /= len; s /= len; }
  const fx = Math.sin(b.yaw);
  const fz = Math.cos(b.yaw);
  // Right of the heading is (−cos yaw, sin yaw) (forward × up).
  const gx = (fx * f - fz * s) * cap;
  const gz = (fz * f + fx * s) * cap;
  const moving = len > 0.01;
  b.vx = approach(b.vx, gx, moving ? ACCEL : BRAKE, dt);
  b.vz = approach(b.vz, gz, moving ? ACCEL : BRAKE, dt);
  const sp = Math.hypot(b.vx, b.vz);
  if (sp > cap) { b.vx *= cap / sp; b.vz *= cap / sp; }
  if (!moving && sp < 0.02) { b.vx = 0; b.vz = 0; }
  const next = collide(b.x, b.z, b.vx * dt, b.vz * dt, bounds, obstacles);
  b.walked += Math.hypot(next.x - b.x, next.z - b.z);
  // A wall eats the velocity into it, so pressing on and letting go does not shoot along it afterwards.
  if (dt > 0) { b.vx = (next.x - b.x) / dt; b.vz = (next.z - b.z) / dt; }
  b.x = next.x;
  b.z = next.z;
  return { hit: next.hit };
}

export function speedOf(b: Body): number {
  return Math.hypot(b.vx, b.vz);
}

/** Vertical head bob for the walked distance and speed; 0 when standing or under reduced motion. */
export function headBob(b: Body, reduced: boolean): number {
  if (reduced) return 0;
  const k = Math.min(1, speedOf(b) / WALK_SPEED);
  return Math.sin(b.walked * BOB_PER_M * Math.PI) * BOB_AMP * k;
}

export function clampPitch(p: number): number {
  return Math.max(-PITCH_MAX, Math.min(PITCH_MAX, p));
}

/** Smallest signed angle a − b. */
export function angleDiff(a: number, b: number): number {
  return Math.atan2(Math.sin(a - b), Math.cos(a - b));
}

/** Smooth in-out over 0..1. */
export function easeInOut(u: number): number {
  const v = Math.max(0, Math.min(1, u));
  return v < 0.5 ? 4 * v * v * v : 1 - Math.pow(-2 * v + 2, 3) / 2;
}
