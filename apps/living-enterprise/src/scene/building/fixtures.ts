/**
 * The ceiling light fixtures of each floor, in world space, for the lighting rig (src/scene/Lighting.tsx,
 * owner LOOK): the building owns their geometry and position, the rig their colour and intensity.
 * Read the floor in view from `currentFloorView().focus` (floorView.ts); `null` = the tower in section.
 */
import { CEILING_CLEAR, FLOORS, floorY, type FloorIndex } from "@/engine/levels";
import { CEILING_POINT_LIGHTS, CEILING_STRIP_LEN, CEILING_STRIPS_BY_FLOOR } from "../ceilingPlan";

/** How far below the ceiling the linear strips and the warm point lights hang. */
export const STRIP_DROP_M = 0.2;
export const POINT_DROP_M = 0.4;

export interface CeilingFixtures {
  floor: FloorIndex;
  /** World height of the ceiling (underside of the slab above). */
  ceilingY: number;
  /** Linear strips: centre, world, each `stripLength` long along x. */
  strips: readonly (readonly [number, number, number])[];
  stripLength: number;
  /** The four warm point lights, world. */
  points: readonly (readonly [number, number, number])[];
}

export function ceilingFixtures(floor: FloorIndex): CeilingFixtures {
  const ceilingY = floorY(floor) + CEILING_CLEAR;
  return {
    floor,
    ceilingY,
    strips: CEILING_STRIPS_BY_FLOOR[floor].map(([x, z]) => [x, ceilingY - STRIP_DROP_M, z] as const),
    stripLength: CEILING_STRIP_LEN,
    points: CEILING_POINT_LIGHTS.map(([x, z]) => [x, ceilingY - POINT_DROP_M, z] as const),
  };
}

export const CEILING_FIXTURES: Readonly<Record<FloorIndex, CeilingFixtures>> = Object.fromEntries(FLOORS.map((f) => [f, ceilingFixtures(f)])) as Record<FloorIndex, CeilingFixtures>;
