/**
 * How full each floor looks (R3 DENSITY, owner: "nhìn 1 lượt 3 tầng thấy cty trống nhiều"), as a number: sample the
 * floor plane of one storey on a grid, keep the cells a camera actually sees, and say what share of them lies under
 * something: a team pod's rug, a desk or chair, a piece of furniture, a column or plant, or a workplace zone's rug
 * (building/zones.ts). What is left is open floor.
 *
 * What counts as seen, for the tower in section (the cut-away overview, plan.ts SECTION_Z): inside the frame; upper floors only
 * behind the section line, where the building draws them; and, for a floor with another above it, only along sight lines
 * that cross the section plane under the slab above (the floor above hides the rest). The atrium's void is no floor.
 *
 * What counts as covered: inside a rug, or within REACH_M of a box (a desk, a chair, a fixture): the half of a
 * walking lane that belongs to what it serves, so a 1.2 m aisle between two desks is not "empty" but a 6 m
 * stretch of bare tile is. Pure: no three.js.
 */
import { FLOOR_COUNT, SLAB_T, floorY, type FloorIndex } from "@/engine/levels";
import type { Vec3 } from "@/domain/types";
import type { Box } from "../floorplan";
import { atriumOpening, HALF_D, HALF_W, rectContains, SECTION_Z } from "./plan";
import type { Zone } from "./zones";

/** Sample pitch, metres. */
export const GRID_M = 0.5;
/** Half a walking lane, metres. */
export const REACH_M = 0.5;
/** The bar (owner): every floor of the tower in section has at least this share of its visible floor covered. */
export const DENSITY_MIN = 0.7;
/** Samples stay this far inside the glass. */
const WALL_M = 0.15;

export interface View { position: Vec3; target: Vec3; fovDeg: number; aspect: number }
export interface PodRug { x: number; z: number; w: number; d: number }

/** What lies on the floor: pod rugs, oriented boxes (desks, chairs, fixtures, columns, plants), zone rugs. */
export interface Covers { pods: readonly PodRug[]; boxes: readonly Box[]; zones: readonly Pick<Zone, "x" | "z" | "w" | "d">[] }

export interface Coverage { floor: FloorIndex; seen: number; covered: number; share: number }

const sub = (a: Vec3, b: Vec3): Vec3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const dot = (a: Vec3, b: Vec3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a: Vec3, b: Vec3): Vec3 => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const unit = (a: Vec3): Vec3 => { const l = Math.hypot(...a); return [a[0] / l, a[1] / l, a[2] / l]; };

/** Is the floor point (x, floorY, z) inside the frame, and not hidden by the section? */
export function seenFromSection(view: View, floor: FloorIndex, x: number, z: number): boolean {
  if (floor > 0 && z >= SECTION_Z) return false;
  const [cx, cy, cz] = view.position;
  const y = floorY(floor);
  if (floor < FLOOR_COUNT - 1 && z < SECTION_Z && cz > SECTION_Z) {
    const t = (cz - SECTION_Z) / (cz - z);
    if (cy + (y - cy) * t > floorY(floor + 1) - SLAB_T) return false;
  }
  const f = unit(sub(view.target, view.position));
  const r = unit(cross(f, [0, 1, 0]));
  const u = cross(r, f);
  const d: Vec3 = [x - cx, y - cy, z - cz];
  const depth = dot(d, f);
  if (depth <= 0) return false;
  const tanV = Math.tan((view.fovDeg * Math.PI) / 360);
  return Math.abs(dot(d, r) / (depth * tanV * view.aspect)) <= 1 && Math.abs(dot(d, u) / (depth * tanV)) <= 1;
}

function covered(c: Covers, x: number, z: number): boolean {
  for (const p of c.pods) if (Math.abs(x - p.x) <= p.w / 2 && Math.abs(z - p.z) <= p.d / 2) return true;
  for (const q of c.zones) if (Math.abs(x - q.x) <= q.w / 2 && Math.abs(z - q.z) <= q.d / 2) return true;
  for (const b of c.boxes) {
    const dx = x - b.x;
    const dz = z - b.z;
    const cs = Math.cos(b.yaw);
    const sn = Math.sin(b.yaw);
    if (Math.abs(dx * cs - dz * sn) < b.hx + REACH_M && Math.abs(dx * sn + dz * cs) < b.hz + REACH_M) return true;
  }
  return false;
}

/** The share of the floor the view sees that lies under something. */
export function floorCoverage(view: View, floor: FloorIndex, c: Covers): Coverage {
  const opening = atriumOpening(floor);
  let seen = 0;
  let hit = 0;
  for (let x = -HALF_W + WALL_M; x <= HALF_W - WALL_M; x += GRID_M) {
    for (let z = -HALF_D + WALL_M; z <= HALF_D - WALL_M; z += GRID_M) {
      if (opening && rectContains(opening, x, z)) continue;
      if (!seenFromSection(view, floor, x, z)) continue;
      seen++;
      if (covered(c, x, z)) hit++;
    }
  }
  return { floor, seen, covered: hit, share: seen === 0 ? 0 : hit / seen };
}
