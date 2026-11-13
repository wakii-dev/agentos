/**
 * Where the simulated half of "Hai tương lai" (spec R-26) puts the Δ extra desks: on the department's own
 * floor, on the pod grid (2.3 m across, 2.25 m between rows, the formation of src/demo/layout.ts), at the
 * free spots nearest the department's people. A spot is free when a whole workstation (chair behind the
 * seat, desk in front, the aisle around it) clears every obstacle the walk mode knows on that floor (desks,
 * chairs, columns, plants, the atrium, the stair, the lift, rooms and fixtures: floorplan.floorObstacles)
 * and stays inside the outer walls. Upper floors keep their desks behind the section line, as the real pods
 * do (plan.SECTION_Z), so the tower in section never cuts one. Pure, deterministic, no three.js.
 */
import type { FloorRect } from "@/engine/levels";
import { SEAT_PITCH_X, SEAT_PITCH_Z } from "@/demo/layout";

export interface SeatXZ { x: number; z: number }

/**
 * A workstation around its seat (the person sits at the origin facing +z): the chair's back at −0.35, the
 * desk's front edge at 0.78 + 0.36, half the desk's 1.5 m width across, plus a 0.2 m aisle all round.
 */
export const EXTRA_FOOTPRINT: FloorRect = { minX: -0.95, maxX: 0.95, minZ: -0.55, maxZ: 1.34 };

/** Grid steps searched each way from the anchor: wide enough for any floor (48 m × 40 m). */
const REACH = 14;

const overlaps = (a: FloorRect, b: FloorRect) => a.minX < b.maxX && b.minX < a.maxX && a.minZ < b.maxZ && b.minZ < a.maxZ;

function footprintAt(x: number, z: number): FloorRect {
  return { minX: x + EXTRA_FOOTPRINT.minX, maxX: x + EXTRA_FOOTPRINT.maxX, minZ: z + EXTRA_FOOTPRINT.minZ, maxZ: z + EXTRA_FOOTPRINT.maxZ };
}

export interface ExtraSeatInput {
  /** The grid's origin: one of the department's seats, so new desks line up with the pod. */
  gridOrigin: SeatXZ;
  /** Nearest first from here: the middle of the department's people. */
  centre: SeatXZ;
  count: number;
  obstacles: readonly FloorRect[];
  bounds: FloorRect;
  /** Upper floors: a desk's footprint stays behind this z (the section line). */
  maxZ?: number;
}

/**
 * Up to `count` free seats, nearest the centre first (ties by z, then x, so the result never depends on
 * float noise). Fewer only when the floor is full; the caller reports what it drew.
 */
export function extraSeats({ gridOrigin, centre, count, obstacles, bounds, maxZ = Infinity }: ExtraSeatInput): SeatXZ[] {
  if (count <= 0) return [];
  const free: (SeatXZ & { d: number })[] = [];
  for (let i = -REACH; i <= REACH; i++) {
    for (let j = -REACH; j <= REACH; j++) {
      const x = gridOrigin.x + i * SEAT_PITCH_X;
      const z = gridOrigin.z + j * SEAT_PITCH_Z;
      const f = footprintAt(x, z);
      if (f.minX < bounds.minX || f.maxX > bounds.maxX || f.minZ < bounds.minZ || f.maxZ > bounds.maxZ || f.maxZ > maxZ) continue;
      if (obstacles.some((o) => overlaps(f, o))) continue;
      free.push({ x, z, d: (x - centre.x) ** 2 + (z - centre.z) ** 2 });
    }
  }
  free.sort((a, b) => a.d - b.d || a.z - b.z || a.x - b.x);
  // On the grid, two spots never overlap (2.3 m > 1.9 m across, 2.25 m > 1.89 m deep): no second pass needed.
  return free.slice(0, count).map(({ x, z }) => ({ x, z }));
}
