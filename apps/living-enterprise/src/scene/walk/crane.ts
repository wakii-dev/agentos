/**
 * The follow camera between floors (three floors, Stage 6B): a straight move from a shot on one floor
 * to a shot on another would pass through a slab. Instead the camera cranes: across to the building's
 * vertical shaft at its own height, up or down the shaft, then on to the new shot; out of the building
 * (the wide shot of the Value Reveal) it leaves horizontally through the front glazing first. Pure: the
 * waypoints for a move, or none when the straight move crosses no slab inside the building.
 */
import type { Vec3 } from "@/domain/types";
import { FLOOR_COUNT, floorY } from "@/engine/levels";
import type { P2 } from "../floorplan";

export interface Footprint { minX: number; maxX: number; minZ: number; maxZ: number }
interface Pose { position: Vec3; target: Vec3 }

/** Out of the building: this far in front of the glazing. */
const OUT_M = 2.5;
/** Within this of the shaft centre a crossing goes through the void, not a slab. */
const SHAFT_R = 1.6;

const inside = (p: Vec3, f: Footprint) => p[0] > f.minX && p[0] < f.maxX && p[2] > f.minZ && p[2] < f.maxZ;

/** Does the straight segment a → b cross a slab (floors 1.., and the roof) inside the footprint, away from the shaft? */
export function crossesSlab(a: Vec3, b: Vec3, f: Footprint, shaft: P2 | null): boolean {
  for (let k = 1; k <= FLOOR_COUNT; k++) {
    const y = floorY(k);
    if ((a[1] - y) * (b[1] - y) >= 0) continue;
    const u = (y - a[1]) / (b[1] - a[1]);
    const p: Vec3 = [a[0] + (b[0] - a[0]) * u, y, a[2] + (b[2] - a[2]) * u];
    if (!inside(p, f)) continue;
    if (shaft && Math.hypot(p[0] - shaft[0], p[2] - shaft[1]) < SHAFT_R) continue;
    return true;
  }
  return false;
}

/** Waypoints (camera positions, looking at the destination's target) between two poses; [] = go straight. */
export function craneWaypoints(from: Pose, to: Pose, f: Footprint, shaft: P2 | null): Pose[] {
  const a = from.position;
  const b = to.position;
  if (!crossesSlab(a, b, f, shaft)) return [];
  const look = to.target;
  const at = (x: number, y: number, z: number): Pose => ({ position: [x, y, z], target: look });
  const aIn = inside(a, f);
  const bIn = inside(b, f);
  if (aIn && !bIn) return [at(a[0], a[1], f.maxZ + OUT_M)];
  if (!aIn && bIn) return [at(b[0], b[1], f.maxZ + OUT_M)];
  if (!shaft) return [at(a[0], a[1], f.maxZ + OUT_M), at(b[0], b[1], f.maxZ + OUT_M)];
  return [at(shaft[0], a[1], shaft[1]), at(shaft[0], b[1], shaft[1])];
}
