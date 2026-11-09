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
import { HALF_D, HALF_W, HEAD_OF_TECH_RECT, LIFT_DOOR, STAIR_SPOT } from "./plan";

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

/**
 * Arrive on the ground floor just inside the entrance, to the right of reception, looking diagonally
 * into the lobby (reception, the lounge, the stair and the lit glass lift ahead; round 2: the old spawn
 * faced the reception desk 1.6 m away); on the others just out of the lift doors, turned towards the
 * back of the floor where its pods are (WALK round 2: facing +x looked at the side glass). Gate 6B round
 * 2b: a step further out of the doors (+1.0 m, was +0.4) and turned 11° off the back wall, so the lift's
 * call panel (1.5 m away before) is out of the first view.
 */
const SPAWN: Readonly<Record<FloorIndex, { x: number; z: number; yaw: number }>> = {
  0: { x: 4.2, z: 18.6, yaw: Math.atan2(-0.3, -0.95) },
  1: { x: LIFT_DOOR[0] + 1.0, z: LIFT_DOOR[1], yaw: Math.atan2(-0.2, -0.98) },
  2: { x: LIFT_DOOR[0] + 1.0, z: LIFT_DOOR[1], yaw: Math.atan2(-0.2, -0.98) },
};

const sameRect = (a: FloorRect, b: FloorRect) => Math.abs(a.minX - b.minX) + Math.abs(a.maxX - b.maxX) + Math.abs(a.minZ - b.minZ) + Math.abs(a.maxZ - b.maxZ) < 1e-6;

/** A walkable over a roster source; memoised per roster array. `noNamedPlace`: nobody named is on the floor (Live Mode), so no desk is drawn there to walk round. */
export function buildWalkable(source: () => { people: readonly Seated[]; departments: Department[]; noNamedPlace?: boolean }): Walkable {
  let seen: readonly Seated[] | null = null;
  let byFloor = new Map<FloorIndex, FloorRect[]>();
  return {
    bounds: () => ({ minX: -HALF_W + WALL_INSET_M, maxX: HALF_W - WALL_INSET_M, minZ: -HALF_D + WALL_INSET_M, maxZ: HALF_D - WALL_INSET_M }),
    obstacles(floor) {
      const { people, departments, noNamedPlace } = source();
      if (people !== seen) { seen = people; byFloor = new Map(); }
      let hit = byFloor.get(floor);
      if (!hit) {
        hit = floorObstacles([...people], departments, floor).map(boxRect);
        if (noNamedPlace) hit = hit.filter((r) => !sameRect(r, HEAD_OF_TECH_RECT));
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
  return { people: peopleOf(s), departments: s.departments, noNamedPlace: s.namedPeople.length === 0 };
});

registerWalkable(BUILDING_WALKABLE);
