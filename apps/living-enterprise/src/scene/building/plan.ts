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
import { fx, lounge, R0, R90, R180 } from "./kit";
import { ZONE_FIXTURES } from "./zones";

export const HALF_W = OFFICE.width / 2;
export const HALF_D = OFFICE.depth / 2;

/** The void through floors 1 and 2, front centre: the stair and the lift sit in and beside it. */
export const ATRIUM: FloorRect = { minX: -4.6, maxX: 4.6, minZ: 5, maxZ: 13.6 };

/**
 * Where floor 2's slab starts again over the atrium (Gate 6B blind review, round 2b): its opening is the
 * front of the void only, where the upper flight comes up and the intro camera rises (introPath.ts
 * RISE_Z). Behind it floor 2 is solid floor up to its middle-row pods, so the default view stands over
 * the void and looks across floor, not over a balustrade and down the void (no pose with the hero pods
 * at 80–150 px keeps the full-depth void's back rail out of mid-frame, src/scene/defaultFrame.test.ts).
 * The upper flight passes under it with 2.4 m of headroom (FLIGHTS[1] is 1.8 m up at this line).
 */
export const UPPER_OPENING_Z = 8.4;

/** The opening cut through a floor's slab over the atrium; `null` on the ground floor (no void below). */
export function atriumOpening(floor: FloorIndex): FloorRect | null {
  if (floor === 0) return null;
  return floor === FLOORS[FLOORS.length - 1] ? { ...ATRIUM, minZ: UPPER_OPENING_Z } : ATRIUM;
}

/** The opening in a floor's ceiling: the floor above's slab opening; under the roof, the whole atrium's skylight. */
export function openingAbove(floor: FloorIndex): FloorRect {
  return floor === FLOORS[FLOORS.length - 1] ? ATRIUM : (atriumOpening((floor + 1) as FloorIndex) ?? ATRIUM);
}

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

/**
 * Where the head of Systems and Technology sits (floor 2, demo/namedPeople.ts): on the building's axis, on the line of the department's
 * two central team leads (their seats at x ±5, z -7), under the company's board and against the sunset of the back facade. This is the
 * one place on the axis with room for a large desk: further back the department's innermost desks leave 1.6 m (x -0.8 to 0.8 at z -11.5).
 */
export const HEAD_OF_TECH_PLACE = { floor: 2 as FloorIndex, x: 0, z: -7 } as const;
/**
 * The low platform his desk and chair stand on, seat-local (z towards the room): the height of its top and how far it reaches (m). No
 * wider than this: the routes between the back row and the middle pods (work packets, people) keep their way down the centre, past
 * its side (followCamera.test.ts; at hx 1.26 a handoff's route swings out round the whole pod, out of the follow shot's frame).
 */
export const HEAD_OF_TECH_PLINTH = { y: 0.16, hx: 1.22, back: 0.5, front: 1.42 } as const;
/** The platform on the plan: one cannot walk through it. In Live Mode, which has no desk there, walking leaves it out (walkable.ts). */
export const HEAD_OF_TECH_RECT: FloorRect = {
  minX: HEAD_OF_TECH_PLACE.x - HEAD_OF_TECH_PLINTH.hx, maxX: HEAD_OF_TECH_PLACE.x + HEAD_OF_TECH_PLINTH.hx,
  minZ: HEAD_OF_TECH_PLACE.z - HEAD_OF_TECH_PLINTH.back, maxZ: HEAD_OF_TECH_PLACE.z + HEAD_OF_TECH_PLINTH.front,
};

/** Furniture that is not a workstation; each kind has one footprint (local, facing +z). */
export type FixtureKind =
  | "sofa" | "armchair" | "coffeeTable" | "booth" | "meetingPod" | "bookshelf" | "pantry"
  | "mediaWall" | "greenWall" | "planter" | "partition" | "standTable"
  // R3 DENSITY (building/zones.ts): glass meeting room, collaboration table, mobile whiteboard, file storage, retail display, service counter.
  | "glassRoom" | "collabTable" | "whiteboard" | "storage" | "display" | "counter" | "bench";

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
  glassRoom: [2.7, 1.9],
  collabTable: [1.9, 0.95],
  whiteboard: [0.8, 0.25],
  storage: [1.5, 0.3],
  display: [1.1, 0.5],
  counter: [2.0, 0.45],
  bench: [1.3, 0.32],
};

/** Every fixture of the building. Placed in the space the pods leave on each floor (src/demo/layout.ts). */
export const FIXTURES: readonly Fixture[] = [
  // Ground floor (R3 DENSITY): the lobby's lounges and planters, the library and lounge in the back-left corner, booths and
  // a media wall in the back-right, bookshelves on the right wall. The café, the showroom and the meeting hubs are zones
  // (zones.ts); the middle row is FPT Shop's three teams.
  fx(0, "bookshelf", -19.6, -19.55), fx(0, "bookshelf", -16.9, -19.55), fx(0, "bookshelf", -14.2, -19.55),
  ...lounge(0, -15.5, -17.4, R0),
  fx(0, "greenWall", -23.6, -10, R90),
  fx(0, "booth", 19.2, -18.4), fx(0, "booth", 17.4, -18.4), fx(0, "booth", 15.6, -18.4),
  ...lounge(0, 14.0, -16.4, R0),
  fx(0, "bookshelf", 21.4, -1.2, -R90), fx(0, "bookshelf", 21.4, 1.6, -R90),
  fx(0, "mediaWall", 23.75, -10.6, -R90),
  // The lobby (round 2, "not sparse"): a lounge facing the atrium and the stair, low planters along the front glass.
  ...lounge(0, -7.6, 11, R90), fx(0, "planter", -12.6, 19.0), fx(0, "planter", 12.6, 19.0),
  // ...and under the atrium, between the stair and the lift: a lounge island backed by a low planter.
  ...lounge(0, 2.0, 6.9, R0), fx(0, "planter", 2.0, 5.7),
  // Floor 1, Long Châu: the pharmacies' three teams and Vaccination across the middle, HR at the back right. Pantry at the
  // back right with the stand tables, bookshelves and a green wall at the back, two meeting pods and booths at the front,
  // a lounge in the front-right corner; the library, the hub and the project tables are zones.
  fx(1, "pantry", 15, -17.6), fx(1, "standTable", 12.8, -13.6), fx(1, "standTable", 17.2, -13.6),
  fx(1, "bookshelf", -19.6, -19.55), fx(1, "bookshelf", -16.9, -19.55), fx(1, "bookshelf", -14.2, -19.55),
  fx(1, "greenWall", -4, -19.6), fx(1, "mediaWall", 6.4, -19.65),

  fx(1, "meetingPod", -18.2, 15.6),
  fx(1, "booth", 21.6, 7.4), fx(1, "booth", 21.6, 9.2), fx(1, "booth", 21.6, 11.0),
  ...lounge(1, 15.6, 15.2, R180),
  // Floor 2, back office: pantry and lounge across the front, booths, a library wall by the meeting room.
  fx(2, "pantry", -15.5, 17.6, R180), fx(2, "standTable", -17.6, 13.8), fx(2, "standTable", -13.4, 13.8),
  ...lounge(2, 15.4, 15.6, R180), fx(2, "greenWall", 23.6, 9.4, -R90),
  fx(2, "booth", -21.6, 7.6), fx(2, "booth", -21.6, 9.4), fx(2, "booth", -21.6, 11.2),
  fx(2, "bookshelf", -9.9, -18.2, R90), fx(2, "bookshelf", 9.9, -18.2, -R90),
  fx(2, "mediaWall", -14.6, -19.65), fx(2, "mediaWall", 14.6, -19.65),
  // final-look: the left partition (x -9.4) is gone; it stood in the lower left of the default view, in front of the hero pod.
  fx(2, "partition", 10.3, 1.4, R90),
  // A lounge at the front left of floor 2, beside the atrium and facing it (polish after Gate 6B: the
  // sofa and table that stood on the slab over the back of the atrium filled the bottom centre of the
  // default view, a sofa back and empty floor in front of the people). look-2: the low planter that took their
  // place against the atrium's back rail is gone too: it stood in the bottom centre, over the prompt.
  ...lounge(2, -8.2, 9.6, R90),
  // The zones' fixtures (zones.ts).
  ...ZONE_FIXTURES,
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
  const opening = atriumOpening(floor);
  if (opening) out.push(opening);
  for (const f of FLIGHTS) if (f.from === floor) out.push(flightRect(f));
  if (floor === 0) {
    out.push(box(RECEPTION.x, RECEPTION.z, RECEPTION.w / 2 + 0.1, RECEPTION.d / 2 + 0.1), box(-3.6, RECEPTION.z + 0.2, 0.3, 0.08));
    for (const [x, z] of LOBBY_SOFAS) out.push(box(x, z, 1.2, 0.5), box(x, z - 1.6, 0.55, 0.55));
  }
  if (floor === HEAD_OF_TECH_PLACE.floor) out.push(HEAD_OF_TECH_RECT);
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
