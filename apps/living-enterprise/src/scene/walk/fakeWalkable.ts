/**
 * A small test building for walk-mode unit tests (not used by the app): a 20 × 16 m plate per floor,
 * a desk block in the middle, a wall across the back with a door gap, and a lift at the east side
 * on every floor, lined up.
 */
import type { FloorIndex, FloorRect, Walkable } from "@/engine/levels";

export const FAKE_BOUNDS: FloorRect = { minX: -10, maxX: 10, minZ: -8, maxZ: 8 };
/** The desk block, and the back wall with a 2 m door between x 3 and 5. */
export const DESK_BLOCK: FloorRect = { minX: -2, maxX: 2, minZ: -1, maxZ: 1 };
export const FAKE_OBSTACLES: FloorRect[] = [
  DESK_BLOCK,
  { minX: -10, maxX: 3, minZ: -4.1, maxZ: -3.9 },
  { minX: 5, maxX: 10, minZ: -4.1, maxZ: -3.9 },
];
export const LIFT = { x: 8, z: 2 };

export function fakeWalkable(): Walkable {
  const perFloor = new Map<FloorIndex, FloorRect[]>();
  return {
    bounds: () => FAKE_BOUNDS,
    obstacles: (f) => { let o = perFloor.get(f); if (!o) { o = FAKE_OBSTACLES.map((r) => ({ ...r })); perFloor.set(f, o); } return o; },
    portals: () => ([0, 1, 2] as FloorIndex[]).map((floor) => ({ kind: "lift" as const, floor, x: LIFT.x, z: LIFT.z })),
    spawn: () => ({ x: 0, z: 6, yaw: Math.PI }),
  };
}
