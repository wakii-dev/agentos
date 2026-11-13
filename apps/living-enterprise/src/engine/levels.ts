/**
 * The building's floors: ONE source for how many there are and at what height they sit, so the
 * scene (geometry, people, anchors), the camera (overview, walk mode, follow) and the UI (floor
 * picker) agree. Owner (2026-11-07): "tôi muốn ít nhất cty có 3 tầng".
 *
 * Floor 0 is the ground floor. A desk's `workstation.position[1]` is its floor's `floorY`.
 */

/** Number of office floors. */
export const FLOOR_COUNT = 3;

/** Floor-to-floor height in metres (slab included). */
export const FLOOR_HEIGHT = 4.6;

/** Slab thickness (structure + raised floor), part of `FLOOR_HEIGHT`. */
export const SLAB_T = 0.34;

/** Clear height of a storey: walking surface to the underside of the slab above. */
export const CEILING_CLEAR = FLOOR_HEIGHT - SLAB_T;

/** Height of the whole building above the ground floor's walking surface (roof slab included). */
export const BUILDING_HEIGHT = FLOOR_COUNT * FLOOR_HEIGHT;

export type FloorIndex = 0 | 1 | 2;

export const FLOORS: readonly FloorIndex[] = [0, 1, 2];

/** World height of a floor's walking surface. */
export function floorY(floor: number): number {
  return floor * FLOOR_HEIGHT;
}

/** The floor a world height belongs to (clamped to the building). */
export function floorOf(y: number): FloorIndex {
  const f = Math.floor((y + FLOOR_HEIGHT * 0.25) / FLOOR_HEIGHT);
  return Math.max(0, Math.min(FLOOR_COUNT - 1, f)) as FloorIndex;
}

/** An axis-aligned obstacle on one floor, in scene metres (walk-mode collision). */
export interface FloorRect {
  minX: number;
  maxX: number;
  minZ: number;
  maxZ: number;
}

/** A way between floors the visitor can use in walk mode. */
export interface FloorPortal {
  kind: "stairs" | "lift";
  floor: FloorIndex;
  /** Where to stand to use it, and where one arrives on the target floor. */
  x: number;
  z: number;
}

/**
 * Walk-mode contract. The building owns the implementation (`src/scene/building/walkable.ts`
 * registers it); walk mode only reads it. Until the building registers one, the floor is an empty
 * box the size of the plate.
 */
export interface Walkable {
  /** Interior bounds of a floor (outer walls). */
  bounds(floor: FloorIndex): FloorRect;
  /** Things one cannot walk through on a floor: desks, partitions, walls, furniture, stair wells. */
  obstacles(floor: FloorIndex): readonly FloorRect[];
  /** Stairs and lifts, per floor. */
  portals(): readonly FloorPortal[];
  /** A good place to arrive on a floor (lobby / lift doors), facing direction in radians. */
  spawn(floor: FloorIndex): { x: number; z: number; yaw: number };
}

let registered: Walkable | null = null;

export function registerWalkable(w: Walkable): void {
  registered = w;
}

const FALLBACK: Walkable = {
  bounds: () => ({ minX: -24, maxX: 24, minZ: -20, maxZ: 20 }),
  obstacles: () => [],
  portals: () => [],
  spawn: () => ({ x: 0, z: 16, yaw: Math.PI }),
};

export function walkable(): Walkable {
  return registered ?? FALLBACK;
}
