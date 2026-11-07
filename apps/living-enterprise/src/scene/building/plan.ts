/**
 * The tower's architecture as data (Stage 6B, owner: "ít nhất cty có 3 tầng, nội thất xịn hơn nhiều hơn"):
 * the atrium cut through the slabs, the feature stair and the glass lift, the section line of the
 * cut-away overview, and every piece of furniture that is not a workstation, per floor. ONE source:
 * the renderer draws from here, walking routes and walk mode collide with the same rectangles
 * (`staticObstacles`), so nothing can be walked through that is drawn, or the other way round.
 *
 * Plan coordinates in scene metres (origin = plate centre, +z = the street front and the entrance).
 * Heights are per floor: add `floorY(floor)`. Pure: no three.js.
 */
import { MEETING_ROOM, OFFICE } from "@/engine/presets";
import { FLOORS, FLOOR_HEIGHT, type FloorIndex, type FloorRect } from "@/engine/levels";

export const HALF_W = OFFICE.width / 2;
export const HALF_D = OFFICE.depth / 2;

/** The void through floors 1 and 2, front centre: the stair and the lift sit in and beside it. */
export const ATRIUM: FloorRect = { minX: -4.6, maxX: 4.6, minZ: 5, maxZ: 13.6 };

/**
 * The cut-away overview shows the upper floors back from this line only (a section along the
 * atrium's back edge): floor 0's front pods under it, floor 1's in the middle, floor 2 behind, like
 * terraces. The ground floor is never cut.
 */
export const SECTION_Z = ATRIUM.minZ;

/** Width of a stair flight. */
export const FLIGHT_W = 1.5;

/** One straight flight of the scissor stair, from `floor` to the floor above. */
export interface Flight { from: FloorIndex; x: number; zBottom: number; zTop: number }

/** 0 → 1 rises towards the back, 1 → 2 towards the front, side by side inside the atrium. */
export const FLIGHTS: readonly Flight[] = [
  { from: 0, x: -3.2, zBottom: 13.2, zTop: 5.4 },
  { from: 1, x: -1.35, zBottom: 5.4, zTop: 13.2 },
];

export const RISERS = 26;
export const RISER_M = FLOOR_HEIGHT / RISERS;

/** The glass lift shaft, beside the atrium, through every floor; its doors face +x. */
export const LIFT: FloorRect = { minX: 4.8, maxX: 7.0, minZ: 8.0, maxZ: 10.4 };
export const LIFT_DOOR: readonly [number, number] = [7.8, 9.2];

/** Where one uses the stair on each floor (bottom of the flight up, or top of the flight that arrives). */
export const STAIR_SPOT: Readonly<Record<FloorIndex, readonly [number, number]>> = {
  0: [-3.2, 14.0],
  1: [-2.3, 4.3],
  2: [-1.35, 14.3],
};

/** Reception desk, ground floor, facing the entrance. */
export const RECEPTION = { x: 0, z: 16.4, w: 4.4, d: 0.8 } as const;

/** Furniture that is not a workstation; each kind has one footprint (local, facing +z). */
export type FixtureKind =
  | "sofa" | "armchair" | "coffeeTable" | "booth" | "meetingPod" | "bookshelf" | "pantry"
  | "mediaWall" | "greenWall" | "planter" | "partition" | "standTable";

export interface Fixture { kind: FixtureKind; floor: FloorIndex; x: number; z: number; ry: number }

/** Half extents [hx, hz] of each kind's footprint before rotation; `null` = walk through it (none yet). */
export const FOOTPRINT: Readonly<Record<FixtureKind, readonly [number, number]>> = {
  sofa: [1.25, 0.5],
  armchair: [0.42, 0.42],
  coffeeTable: [0.55, 0.55],
  booth: [0.65, 0.65],
  meetingPod: [1.7, 1.4],
  bookshelf: [1.25, 0.22],
  pantry: [2.15, 1.25],
  mediaWall: [2.6, 0.14],
  greenWall: [3.1, 0.18],
  planter: [1.25, 0.3],
  partition: [1.2, 0.05],
  standTable: [0.45, 0.45],
};

const R0 = 0;
const R90 = Math.PI / 2;
const R180 = Math.PI;
const fx = (floor: FloorIndex, kind: FixtureKind, x: number, z: number, ry = R0): Fixture => ({ kind, floor, x, z, ry });

/** A lounge corner: a sofa facing `ry`, two armchairs across a low table. */
function lounge(floor: FloorIndex, x: number, z: number, ry = R0): Fixture[] {
  const c = Math.cos(ry);
  const s = Math.sin(ry);
  const at = (lx: number, lz: number): [number, number] => [x + lx * c + lz * s, z - lx * s + lz * c];
  const [tx, tz] = at(0, 1.25);
  const [ax, az] = at(-0.85, 2.35);
  const [bx, bz] = at(0.85, 2.35);
  return [fx(floor, "sofa", x, z, ry), fx(floor, "coffeeTable", tx, tz, ry), fx(floor, "armchair", ax, az, ry + R180), fx(floor, "armchair", bx, bz, ry + R180)];
}

/** Every fixture of the building. Placed in the space the pods leave on each floor (src/demo/layout.ts). */
export const FIXTURES: readonly Fixture[] = [
  // Ground floor: café at the front left (seen from the street and the overview), lounges and a library
  // behind it, a green wall, booths and two meeting pods on the right, FPT Shop at the front right.
  fx(0, "pantry", -16, 6.6), fx(0, "standTable", -19, 10.4), fx(0, "standTable", -15.4, 10.4), fx(0, "standTable", -12.2, 11.8),
  fx(0, "planter", -10.7, 9.8, R90),
  fx(0, "bookshelf", -19.6, -19.55), fx(0, "bookshelf", -16.9, -19.55), fx(0, "bookshelf", -14.2, -19.55),
  ...lounge(0, -15.5, -15.2, R0),
  ...lounge(0, -15, -6.6, R0), ...lounge(0, -15, 0.6, R180),
  fx(0, "greenWall", -23.6, -10, R90), ...lounge(0, 0, -2.2, R180), fx(0, "planter", -9.2, -9.6, R90), fx(0, "planter", -9.2, 1.6, R90),
  fx(0, "booth", 21.6, -18.4), fx(0, "booth", 19.8, -18.4), fx(0, "booth", 18.0, -18.4),
  fx(0, "meetingPod", 15.8, -10.6), fx(0, "meetingPod", 15.8, -4.4),
  fx(0, "bookshelf", 21.4, -1.2, -R90), fx(0, "bookshelf", 21.4, 1.6, -R90),
  fx(0, "mediaWall", 23.75, -10.6, -R90),
  fx(0, "partition", 10.6, -1.2, R90), fx(0, "partition", 10.6, -7.6, R90),
  // Floor 1, Long Châu: pantry and library at the back, booths and lounges round the front corners.
  fx(1, "pantry", 15, -17.6), fx(1, "standTable", 12.8, -13.6), fx(1, "standTable", 17.2, -13.6),
  fx(1, "bookshelf", -19.6, -19.55), fx(1, "bookshelf", -16.9, -19.55), fx(1, "bookshelf", -14.2, -19.55),
  ...lounge(1, -15.5, -14.2, R0), ...lounge(1, 1.8, -12.6, R0),
  fx(1, "greenWall", -4, -19.6), fx(1, "mediaWall", 6.4, -19.65),
  fx(1, "meetingPod", -18.2, 9.8), fx(1, "meetingPod", -18.2, 15.6),
  fx(1, "booth", 21.6, 7.4), fx(1, "booth", 21.6, 9.2), fx(1, "booth", 21.6, 11.0),
  ...lounge(1, 15.6, 15.2, R180),
  fx(1, "planter", -10.8, -6.6, R90), fx(1, "planter", 10.8, -6.6, R90),
  fx(1, "partition", 0, -6.4),
  // Floor 2, back office: pantry and lounge across the front, booths, a library wall by the meeting room.
  fx(2, "pantry", -15.5, 17.6, R180), fx(2, "standTable", -17.6, 13.8), fx(2, "standTable", -13.4, 13.8),
  ...lounge(2, 15.4, 15.6, R180), fx(2, "greenWall", 23.6, 9.4, -R90),
  fx(2, "booth", -21.6, 7.6), fx(2, "booth", -21.6, 9.4), fx(2, "booth", -21.6, 11.2),
  fx(2, "bookshelf", -9.9, -18.2, R90), fx(2, "bookshelf", 9.9, -18.2, -R90),
  fx(2, "mediaWall", -14.6, -19.65), fx(2, "mediaWall", 14.6, -19.65),
  fx(2, "partition", -9.4, 1.4, R90), fx(2, "partition", 10.3, 1.4, R90),
];

export function fixturesOn(floor: FloorIndex): Fixture[] {
  return FIXTURES.filter((f) => f.floor === floor);
}

/** Axis-aligned bounds of a footprint rotated by `ry` (rotations here are multiples of 90°, so exact). */
export function rectOf(x: number, z: number, hx: number, hz: number, ry: number): FloorRect {
  const c = Math.abs(Math.cos(ry));
  const s = Math.abs(Math.sin(ry));
  const ex = hx * c + hz * s;
  const ez = hx * s + hz * c;
  return { minX: x - ex, maxX: x + ex, minZ: z - ez, maxZ: z + ez };
}

export function fixtureRect(f: Fixture): FloorRect {
  const [hx, hz] = FOOTPRINT[f.kind];
  return rectOf(f.x, f.z, hx, hz, f.ry);
}

const box = (cx: number, cz: number, hx: number, hz: number): FloorRect => ({ minX: cx - hx, maxX: cx + hx, minZ: cz - hz, maxZ: cz + hz });
const flightRect = (f: Flight): FloorRect => ({ minX: f.x - FLIGHT_W / 2, maxX: f.x + FLIGHT_W / 2, minZ: Math.min(f.zBottom, f.zTop), maxZ: Math.max(f.zBottom, f.zTop) });

/** The tall room / wall at the back centre: the meeting room on floor 2, the brand wall's backing on 0. */
export const BACK_CENTRE: FloorRect = box(MEETING_ROOM.x, MEETING_ROOM.z, MEETING_ROOM.w / 2, MEETING_ROOM.d / 2);

/** Ground-floor lobby sofas either side of the entrance (OfficeFurniture.Lounge). */
export const LOBBY_SOFAS: readonly (readonly [number, number])[] = [[-18.5, HALF_D - 1.3], [18.5, HALF_D - 1.3]];

/**
 * Everything on a floor that is not a desk and that one cannot walk through: the atrium void (upper
 * floors), the stair flight that rises from the floor, the lift shaft, the back-centre room, reception
 * and lobby sofas (ground floor) and every fixture. Desks, columns and plants come from the floor
 * plan (src/scene/floorplan.ts).
 */
export function staticObstacles(floor: FloorIndex): FloorRect[] {
  const out: FloorRect[] = [LIFT, BACK_CENTRE];
  if (floor > 0) out.push(ATRIUM);
  for (const f of FLIGHTS) if (f.from === floor) out.push(flightRect(f));
  if (floor === 0) {
    out.push(box(RECEPTION.x, RECEPTION.z, RECEPTION.w / 2 + 0.1, RECEPTION.d / 2 + 0.1), box(-3.6, RECEPTION.z + 0.2, 0.3, 0.08));
    for (const [x, z] of LOBBY_SOFAS) out.push(box(x, z, 1.2, 0.5), box(x, z - 1.6, 0.55, 0.55));
  }
  for (const f of fixturesOn(floor)) out.push(fixtureRect(f));
  return out;
}

export function rectContains(r: FloorRect, x: number, z: number, pad = 0): boolean {
  return x > r.minX - pad && x < r.maxX + pad && z > r.minZ - pad && z < r.maxZ + pad;
}

/** Distance from a point to a rectangle (0 inside). */
export function rectDistance(r: FloorRect, x: number, z: number): number {
  const dx = Math.max(r.minX - x, 0, x - r.maxX);
  const dz = Math.max(r.minZ - z, 0, z - r.maxZ);
  return Math.hypot(dx, dz);
}

export { FLOORS };
