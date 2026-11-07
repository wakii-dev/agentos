/**
 * The building's walk-mode contract (`Walkable`, src/engine/levels.ts), registered at module load
 * (imported by Office3D.tsx). Built from the same data the renderer draws: the desks of whoever sits
 * on the floor (store roster), columns, plants, credenzas and zone lounges (floorplan.floorObstacles),
 * and the building's fixed furniture, atrium, stair and lift (plan.ts). Nothing here is placed by hand.
 * No `atrium()`: packets change floors at the lift doors (src/scene/packets/route.ts `shaftOf`), a
 * point one can walk to on every floor; the void itself is not.
 */
import type { Department } from "@/domain/types";
import { FLOORS, registerWalkable, type FloorIndex, type FloorPortal, type FloorRect, type Walkable } from "@/engine/levels";
import { useStore } from "@/engine/store";
import { floorObstacles, type Box, type Seated } from "../floorplan";
import { peopleOf } from "../people";
import { HALF_D, HALF_W, LIFT_DOOR, STAIR_SPOT } from "./plan";

/** The glass and its frame: one keeps this far inside the outer walls. */
const WALL_INSET_M = 0.25;

/** Axis-aligned bounds of an oriented plan box. */
export function boxRect(b: Box): FloorRect {
  const c = Math.abs(Math.cos(b.yaw));
  const s = Math.abs(Math.sin(b.yaw));
  const ex = b.hx * c + b.hz * s;
  const ez = b.hx * s + b.hz * c;
  return { minX: b.x - ex, maxX: b.x + ex, minZ: b.z - ez, maxZ: b.z + ez };
}

const PORTALS: readonly FloorPortal[] = FLOORS.flatMap((floor): FloorPortal[] => [
  { kind: "stairs", floor, x: STAIR_SPOT[floor][0], z: STAIR_SPOT[floor][1] },
  { kind: "lift", floor, x: LIFT_DOOR[0], z: LIFT_DOOR[1] },
]);

/** Arrive on the ground floor at the entrance, facing in; on the others at the lift doors, facing out of the car (+x). */
const SPAWN: Readonly<Record<FloorIndex, { x: number; z: number; yaw: number }>> = {
  0: { x: 0, z: HALF_D - 1.2, yaw: Math.PI },
  1: { x: LIFT_DOOR[0] + 0.4, z: LIFT_DOOR[1], yaw: Math.PI / 2 },
  2: { x: LIFT_DOOR[0] + 0.4, z: LIFT_DOOR[1], yaw: Math.PI / 2 },
};

/** A walkable over a roster source; memoised per roster array. */
export function buildWalkable(source: () => { people: readonly Seated[]; departments: Department[] }): Walkable {
  let seen: readonly Seated[] | null = null;
  let byFloor = new Map<FloorIndex, FloorRect[]>();
  return {
    bounds: () => ({ minX: -HALF_W + WALL_INSET_M, maxX: HALF_W - WALL_INSET_M, minZ: -HALF_D + WALL_INSET_M, maxZ: HALF_D - WALL_INSET_M }),
    obstacles(floor) {
      const { people, departments } = source();
      if (people !== seen) { seen = people; byFloor = new Map(); }
      let hit = byFloor.get(floor);
      if (!hit) {
        hit = floorObstacles([...people], departments, floor).map(boxRect);
        byFloor.set(floor, hit);
      }
      return hit;
    },
    portals: () => PORTALS,
    spawn: (floor) => SPAWN[floor],
  };
}

export const BUILDING_WALKABLE = buildWalkable(() => {
  const s = useStore.getState();
  return { people: peopleOf(s), departments: s.departments };
});

registerWalkable(BUILDING_WALKABLE);
