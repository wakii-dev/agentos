/**
 * How full each floor looks (R3 DENSITY, owner: "nhìn 1 lượt 3 tầng thấy cty trống nhiều"), as a number: sample the
 * floor plane of one storey on a grid, keep the cells a camera actually sees, and say what share of them lies under
 * something: a team pod's rug, a desk or chair, a piece of furniture, a column or plant, or a workplace zone's felt rug
 * (building/zones.ts). What is left is open floor.
 *
 * Two ways a camera sees a floor (`Sight`):
 *   section  the tower in section (the cut-away overview, plan.ts SECTION_Z): inside the frame; upper floors only behind
 *            the section line, where the building draws them; and, for a floor with another above it, only along sight
 *            lines that cross the section plane under the slab above (the floor above hides the rest).
 *   floor    one floor with the floors above lifted off (the floor presets, building/floorView.ts): inside the frame.
 * Either way the atrium's void is no floor.
 *
 * What counts as covered: inside a pod's rug or a zone's felt rug, or within REACH_M of a box (a desk, a chair, a
 * fixture): the half of a walking lane that belongs to what it serves, so a 1.2 m aisle between two desks is not "empty"
 * but a 6 m stretch of bare tile is. A decorative inlay (the lobby's stone, zones.ts ZONE_FINISH) is part of the floor,
 * not something on it: it never counts, so only furniture and people can make a floor read as full (density-2 review).
 * Pure: no three.js.
 */
import { FLOOR_COUNT, SLAB_T, floorY, type FloorIndex } from "@/engine/levels";
import type { Vec3 } from "@/domain/types";
import type { Box } from "../floorplan";
import { atriumOpening, HALF_D, HALF_W, rectContains, SECTION_Z } from "./plan";
import { ZONE_FINISH, type Zone } from "./zones";

/** Sample pitch, metres. */
export const GRID_M = 0.5;
/** Half a walking lane, metres. */
export const REACH_M = 0.5;
/** The bar (owner): every floor of the tower in section, and each floor preset, has at least this share of its visible floor covered. */
export const DENSITY_MIN = 0.7;
/** Samples stay this far inside the glass. */
const WALL_M = 0.15;

export interface View { position: Vec3; target: Vec3; fovDeg: number; aspect: number }
export interface PodRug { x: number; z: number; w: number; d: number }
export type Sight = "section" | "floor";

/** What lies on the floor: pod rugs, oriented boxes (desks, chairs, fixtures, columns, plants), zone rugs. */
export interface Covers { pods: readonly PodRug[]; boxes: readonly Box[]; zones: readonly Pick<Zone, "kind" | "x" | "z" | "w" | "d">[] }

export interface Coverage { floor: FloorIndex; seen: number; covered: number; share: number }

const sub = (a: Vec3, b: Vec3): Vec3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const dot = (a: Vec3, b: Vec3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a: Vec3, b: Vec3): Vec3 => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const unit = (a: Vec3): Vec3 => { const l = Math.hypot(...a); return [a[0] / l, a[1] / l, a[2] / l]; };

/** Is the world point inside the view's frame? */
export function inFrame(view: View, p: Vec3): boolean {
  const f = unit(sub(view.target, view.position));
  const r = unit(cross(f, [0, 1, 0]));
  const u = cross(r, f);
  const d = sub(p, view.position);
  const depth = dot(d, f);
  if (depth <= 0) return false;
  const tanV = Math.tan((view.fovDeg * Math.PI) / 360);
  return Math.abs(dot(d, r) / (depth * tanV * view.aspect)) <= 1 && Math.abs(dot(d, u) / (depth * tanV)) <= 1;
}

/** Is the floor point (x, floorY, z) inside the frame, and not hidden by the section? */
export function seenFromSection(view: View, floor: FloorIndex, x: number, z: number): boolean {
  if (floor > 0 && z >= SECTION_Z) return false;
  const [, cy, cz] = view.position;
  const y = floorY(floor);
  if (floor < FLOOR_COUNT - 1 && z < SECTION_Z && cz > SECTION_Z) {
    const t = (cz - SECTION_Z) / (cz - z);
    if (cy + (y - cy) * t > floorY(floor + 1) - SLAB_T) return false;
  }
  return inFrame(view, [x, y, z]);
}

/** Is the floor point seen in the given way? */
export function seenFrom(view: View, floor: FloorIndex, x: number, z: number, sight: Sight): boolean {
  return sight === "section" ? seenFromSection(view, floor, x, z) : inFrame(view, [x, floorY(floor), z]);
}

/** Does a zone's surface count as something on the floor? Felt rugs do; an inlay is floor. */
export const zoneCovers = (z: Pick<Zone, "kind">): boolean => ZONE_FINISH[z.kind] === "felt";

function covered(c: Covers, zones: Covers["zones"], x: number, z: number): boolean {
  for (const p of c.pods) if (Math.abs(x - p.x) <= p.w / 2 && Math.abs(z - p.z) <= p.d / 2) return true;
  for (const q of zones) if (Math.abs(x - q.x) <= q.w / 2 && Math.abs(z - q.z) <= q.d / 2) return true;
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
export function floorCoverage(view: View, floor: FloorIndex, c: Covers, sight: Sight = "section"): Coverage {
  const opening = atriumOpening(floor);
  const rugs = c.zones.filter(zoneCovers);
  let seen = 0;
  let hit = 0;
  for (let x = -HALF_W + WALL_M; x <= HALF_W - WALL_M; x += GRID_M) {
    for (let z = -HALF_D + WALL_M; z <= HALF_D - WALL_M; z += GRID_M) {
      if (opening && rectContains(opening, x, z)) continue;
      if (!seenFrom(view, floor, x, z, sight)) continue;
      seen++;
      if (covered(c, rugs, x, z)) hit++;
    }
  }
  return { floor, seen, covered: hit, share: seen === 0 ? 0 : hit / seen };
}

/**
 * Where a frame's rays land, for one floor with the floors above lifted off (a floor preset; density-2 review: the floor
 * presets framed half bare floor, and floor 0's put the tower's facade in the bottom-left corner). Over a box of the frame
 * (fractions of its width and height, from the top left): `plate` is the share of rays that land on the floor's plate (not
 * the atrium's void), `past` the share that pass its front or side edge: what the frame shows there is the tower's facade
 * below the floor, the ledge, the street; `opening` the share that fall into the atrium's void (the floor below, the stair).
 * A ray past the back edge meets the floor's own back glass, and one over the horizon its windows and sky: none of them.
 */
export interface FrameLanding { plate: number; past: number; opening: number }

export function frameLanding(view: View, floor: FloorIndex, box: readonly [number, number, number, number] = [0, 0, 1, 1], steps = 48): FrameLanding {
  const f = unit(sub(view.target, view.position));
  const r = unit(cross(f, [0, 1, 0]));
  const u = cross(r, f);
  const tanV = Math.tan((view.fovDeg * Math.PI) / 360);
  const y = floorY(floor);
  const opening = atriumOpening(floor);
  let n = 0;
  let plate = 0;
  let past = 0;
  let hole = 0;
  for (let i = 0; i <= steps; i++) {
    for (let j = 0; j <= steps; j++) {
      const nx = 2 * (box[0] + ((box[2] - box[0]) * i) / steps) - 1;
      const ny = 1 - 2 * (box[1] + ((box[3] - box[1]) * j) / steps);
      const d: Vec3 = [0, 1, 2].map((k) => f[k] + nx * tanV * view.aspect * r[k] + ny * tanV * u[k]) as Vec3;
      n++;
      if (d[1] >= 0) continue;
      const t = (y - view.position[1]) / d[1];
      const x = view.position[0] + d[0] * t;
      const z = view.position[2] + d[2] * t;
      if (Math.abs(x) <= HALF_W && Math.abs(z) <= HALF_D) {
        if (opening && rectContains(opening, x, z)) hole++;
        else plate++;
      } else if (z > -HALF_D) past++;
    }
  }
  return { plate: plate / n, past: past / n, opening: hole / n };
}
