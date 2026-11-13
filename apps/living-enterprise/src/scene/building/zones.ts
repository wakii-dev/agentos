/**
 * The workplace zones of each floor, as data (R3 DENSITY, owner: "nhìn 1 lượt 3 tầng thấy cty trống nhiều"): every
 * stretch of floor that is not a team pod belongs to a zone with a purpose — glass meeting rooms, collaboration tables,
 * a pantry, file storage, a library, a showroom, window seating — laid out from templates on the pod grid, so a re-laid
 * floor moves them with it and nothing is placed at random. A zone has a rectangle (its rug, drawn by
 * building/pieces/workplace.ts `zoneRug`; it is also what the floor-density check counts, building/density.ts) and the
 * fixtures a template puts inside it (plan.ts FIXTURES: the renderer draws them and walking collides with them from the
 * same list).
 *
 * The grid is the pods' (src/demo/layout.ts POD_COLUMNS_X / POD_ROWS_Z; zones.test.ts holds the two together): a cell is
 * 10 m across and 8 m deep, the footprint of a pod of up to eight with its aisle. Pure; no three.js.
 */
import type { FloorIndex } from "@/engine/levels";
import type { Fixture } from "./plan";
import { fx, lounge, R0, R180, R90 } from "./kit";

export type ZoneKind = "lobby" | "cafe" | "collab" | "hub" | "library" | "storage" | "showroom" | "boardroom" | "lounge" | "focus" | "window";

export interface Zone {
  id: string; kind: ZoneKind; floor: FloorIndex; x: number; z: number; w: number; d: number;
  /** false: only the rug; the furniture on it is placed by hand in plan.ts FIXTURES (the back-corner libraries, the pantries). The lobby's hall has both. */
  fill: boolean;
}

/** Pod columns and rows, as src/demo/layout.ts has them (zones.test.ts asserts they are equal). */
export const GRID_X = [-15, -5, 5, 15] as const;
export const GRID_Z = { back: -7, middle: 2.2, front: 11.4 } as const;
export const CELL_W = 10;
export const CELL_D = 8;
/** A cell's centre: a pod's head sits 2.25 m ahead of the middle of its two rows. */
export const cellAt = (col: 0 | 1 | 2 | 3, row: keyof typeof GRID_Z): { x: number; z: number } => ({ x: GRID_X[col], z: GRID_Z[row] - 2.25 });

/**
 * Rug colours (felt), one per kind of zone: low-key, so people and furniture read first (look-2: a quarter nearer a warm grey,
 * calmer). final-look (art director: "the orange floor sits close to the amber LED"): a rug whose hue lies near a status LED's
 * hue is a tinted grey (HSL saturation ≤ RUG_NEAR_STATUS_SAT, zones.test.ts), so under the warm dusk light no floor reads as
 * the waiting-for-approval amber, the error red or the processing blue: the café, project and lounge rugs were a warm tan, the
 * showroom a red-brown, the hub and boardroom a slate blue, the library a green; each keeps its hue and lightness at a grey's saturation.
 */
export const ZONE_RUG: Readonly<Record<ZoneKind, string>> = {
  lobby: "#8c8579", cafe: "#635d56", collab: "#655f57", hub: "#4d5258", library: "#4c574f", storage: "#5c5b5b",
  showroom: "#554b49", boardroom: "#494d54", lounge: "#5d5851", focus: "#50555b", window: "#565a61",
};
/** A floor covering within RUG_STATUS_HUE_DEG of a status LED's hue stays at most this saturated (HSL): a grey, never a status colour. */
export const RUG_NEAR_STATUS_SAT = 0.08;
export const RUG_STATUS_HUE_DEG = 30;

/**
 * What a zone's rug is made of: a felt rug, laid under the furniture it gathers, or a polished stone inlay flush with the floor
 * (the lobby). The renderer draws the inlay as stone (pieces/workplace.ts `zoneRug`); the density check counts felt only, since
 * an inlay is floor finish, not something standing on the floor (building/density.ts).
 */
export const ZONE_FINISH: Readonly<Record<ZoneKind, "felt" | "stone">> = {
  lobby: "stone", cafe: "felt", collab: "felt", hub: "felt", library: "felt", storage: "felt",
  showroom: "felt", boardroom: "felt", lounge: "felt", focus: "felt", window: "felt",
};

const zone = (id: string, kind: ZoneKind, floor: FloorIndex, x: number, z: number, w = CELL_W, d = CELL_D, fill = true): Zone => ({ id, kind, floor, x, z, w, d, fill });
const inCell = (id: string, kind: ZoneKind, floor: FloorIndex, col: 0 | 1 | 2 | 3, row: keyof typeof GRID_Z): Zone => {
  const c = cellAt(col, row);
  return zone(id, kind, floor, c.x, c.z);
};

/** The window seating along both side walls: 3.8 m wide, the length the frame shows (upper floors stop at the section line). */
const WING_W = 3.8;
const WING_X = 22;
const wings = (floor: FloorIndex): Zone[] => {
  const [z0, z1] = floor === 0 ? [-19.4, 19.0] : [-19.4, 4.9];
  return [zone(`f${floor}-window-l`, "window", floor, -WING_X, (z0 + z1) / 2, WING_W, z1 - z0), zone(`f${floor}-window-r`, "window", floor, WING_X, (z0 + z1) / 2, WING_W, z1 - z0)];
};

/** Back-corner strips behind the pod rows, either side of the back-centre room: 8.5 m x 5.3 m. */
const strip = (id: string, kind: ZoneKind, floor: FloorIndex, side: -1 | 1, fill = false): Zone => zone(id, kind, floor, side * 15.75, -16.75, 8.5, 5.3, fill);

export const ZONES: readonly Zone[] = [
  // Ground floor: the welcome lobby, a stone hall under the atrium round reception and a wing either side along the front glass
  // (furnished, density-2), FPT Shop's showroom beside its teams, the café beside the Legal pod, and the back row given to
  // people working together.
  zone("f0-lobby", "lobby", 0, 0, 12.4, 17, 14),
  zone("f0-lobby-l", "lobby", 0, -14.3, 16.5, 11.6, 5.8),
  zone("f0-lobby-r", "lobby", 0, 14.3, 16.5, 11.6, 5.8),
  inCell("f0-cafe", "cafe", 0, 0, "middle"),
  inCell("f0-showroom", "showroom", 0, 1, "middle"),
  inCell("f0-collab", "collab", 0, 0, "back"),
  inCell("f0-hub-l", "hub", 0, 1, "back"),
  inCell("f0-storage", "storage", 0, 2, "back"),
  inCell("f0-hub-r", "hub", 0, 3, "back"),
  strip("f0-library", "library", 0, -1),
  strip("f0-focus", "focus", 0, 1),
  ...wings(0),
  // Floor 1: the pharmacies' three teams and Vaccination in the middle and left of the floor; behind them a project table, a
  // meeting hub and file storage, and a café in the middle row between the two groups.
  inCell("f1-collab", "collab", 1, 1, "back"),
  inCell("f1-hub", "hub", 1, 2, "back"),
  inCell("f1-storage", "storage", 1, 3, "back"),
  inCell("f1-cafe", "cafe", 1, 2, "middle"),
  // The quiet booths stand at the front right, beside the plan's booths along the right wall; the front-left corner keeps a low
  // lounge, open to the view across the floor (density-2: the floor-1 preset looks in from that corner).
  inCell("f1-focus", "focus", 1, 3, "front"),
  inCell("f1-lounge", "lounge", 1, 0, "front"),
  strip("f1-shelves", "library", 1, -1),
  strip("f1-pantry", "cafe", 1, 1),
  ...wings(1),
  // Floor 2: the executive boardroom beside Finance and a project room opposite it; HR's pod takes the back right.
  inCell("f2-collab", "collab", 2, 0, "middle"),
  inCell("f2-boardroom", "boardroom", 2, 3, "middle"),
  strip("f2-storage-l", "storage", 2, -1, true),
  strip("f2-storage-r", "storage", 2, 1, true),
  ...wings(2),
];

export const zonesOn = (floor: FloorIndex): Zone[] => ZONES.filter((z) => z.floor === floor);

/** Window seating: benches facing the glass, a low planter between each pair, the length of the wing. */
function windowSeating(z: Zone): Fixture[] {
  const out: Fixture[] = [];
  const left = z.x < 0;
  const wall = left ? -1 : 1;
  const ry = left ? -R90 : R90;
  const x = z.x + wall * 0.15;
  const z0 = z.z - z.d / 2 + 1.5;
  const z1 = z.z + z.d / 2 - 1.5;
  for (let zz = z0, i = 0; zz <= z1; zz += 2.9, i++) out.push(i % 2 === 0 ? fx(z.floor, "bench", x, zz, ry) : fx(z.floor, "planter", x + wall * 0.1, zz, R90));
  return out;
}

/** What a template puts in a zone, in plan metres; `mirror` flips it left to right (the hubs either side of the back centre). */
function furnish(z: Zone, mirror: boolean): Fixture[] {
  if (!z.fill) return [];
  const f = z.floor;
  const s = mirror ? -1 : 1;
  const { x, z: cz } = z;
  switch (z.kind) {
    case "hub":
      // One glass meeting room with eight seats and two huddle pods, door sides towards the aisle.
      return [fx(f, "glassRoom", x - 2.1 * s, cz), fx(f, "meetingPod", x + 3.2 * s, cz - 2.5), fx(f, "meetingPod", x + 3.2 * s, cz + 2.5)];
    case "boardroom":
      return [fx(f, "glassRoom", x, cz - 1.4), fx(f, "armchair", x - 3.3, cz + 2.5, R180 + 0.5), fx(f, "armchair", x + 3.3, cz + 2.5, R180 - 0.5), fx(f, "coffeeTable", x, cz + 2.7), fx(f, "planter", x - 4.0, cz - 2.6, R90), fx(f, "planter", x + 4.0, cz - 2.6, R90)];
    case "collab":
      return [fx(f, "collabTable", x, cz - 2.5), fx(f, "collabTable", x, cz + 0.2), fx(f, "whiteboard", x - 3.9, cz + 2.9), fx(f, "standTable", x + 3.2, cz + 2.8), fx(f, "standTable", x + 4.2, cz + 2.0), fx(f, "planter", x - 3.6, cz - 3.4)];
    case "library":
      return [fx(f, "bookshelf", x - 2.7, cz - 3.6), fx(f, "bookshelf", x + 2.7, cz - 3.6), fx(f, "armchair", x - 1.3, cz - 0.3, R90), fx(f, "armchair", x + 1.3, cz - 0.3, -R90), fx(f, "coffeeTable", x, cz - 0.3), fx(f, "sofa", x, cz + 2.6, R180), fx(f, "planter", x + 4.2, cz + 1.0, R90)];
    case "storage":
      return z.d < 6
        ? [fx(f, "storage", x - 1.6, cz - 1.9), fx(f, "storage", x + 1.6, cz - 1.9), fx(f, "standTable", x - 2.4, cz + 0.9), fx(f, "standTable", x + 2.4, cz + 0.9), fx(f, "whiteboard", x, cz + 1.9)]
        : [fx(f, "storage", x - 3.2, cz - 3.5), fx(f, "storage", x, cz - 3.5), fx(f, "storage", x + 3.2, cz - 3.5), fx(f, "standTable", x - 2.0, cz + 0.2), fx(f, "standTable", x + 2.0, cz + 0.2), fx(f, "whiteboard", x, cz + 2.8), fx(f, "planter", x - 4.2, cz + 2.6, R90)];
    case "cafe":
      return [fx(f, "pantry", x, cz - 2.3), fx(f, "standTable", x - 3.2, cz + 0.9), fx(f, "standTable", x, cz + 0.9), fx(f, "standTable", x + 3.2, cz + 0.9), fx(f, "planter", x + 4.4, cz + 2.4, R90), fx(f, "planter", x - 4.4, cz + 2.4, R90)];
    case "showroom":
      return [fx(f, "counter", x, cz - 3.0), fx(f, "display", x - 2.6, cz - 0.4), fx(f, "display", x + 2.6, cz - 0.4), fx(f, "display", x - 2.6, cz + 2.4), fx(f, "display", x + 2.6, cz + 2.4)];
    case "focus":
      return [fx(f, "booth", x - 3.2, cz - 3.2), fx(f, "booth", x - 1.6, cz - 3.2), fx(f, "booth", x, cz - 3.2), ...lounge(f, x - 0.5, cz + 0.4, R0), fx(f, "planter", x + 3.6, cz - 3.4)];
    case "lounge":
      // A break-out lounge: two lounge corners side by side, a planter at each end.
      return [...lounge(f, x - 2.4, cz - 1.5, R0), ...lounge(f, x + 2.4, cz - 1.5, R0), fx(f, "planter", x - 4.2, cz + 2.6, R90), fx(f, "planter", x + 4.2, cz + 2.6, R90)];
    case "window":
      return windowSeating(z);
    case "lobby":
      return z.d < CELL_D ? lobbyWing(z) : lobbyHall(z);
  }
}

/**
 * The welcome hall under the atrium (density-2 review: "bare stone round the stair"): around the reception, the stair and the
 * lift that are the plan's own (plan.ts), a waiting lounge either side (sofas round a low table, where visitors wait,
 * demo/lobby.ts), FPT Shop's products on plinths under the atrium and by the entrance, and low planters at its edges.
 * Offsets from the zone's centre; the hand-placed lounges of plan.ts FIXTURES stand on the same stone. Only low pieces: the
 * intro camera and the eye-level view look over them (intro/clearance.ts LOW_TOP_M).
 */
function lobbyHall(z: Zone): Fixture[] {
  const f = z.floor;
  const at = (kind: Fixture["kind"], dx: number, dz: number, ry = R0) => fx(f, kind, z.x + dx, z.z + dz, ry);
  return [
    // Waiting lounges: right, two sofas face to face across a table; left, one sofa facing the entrance. A knee's room (0.45 m)
    // between a sofa and its table.
    at("sofa", 5.9, -0.6), at("coffeeTable", 5.9, 0.9), at("sofa", 5.9, 2.4, R180),
    at("sofa", -6.2, 1.9), at("coffeeTable", -6.2, 3.35),
    // Product plinths: two under the atrium, one beside each lounge.
    at("display", -0.4, -0.2, R90), at("display", 2.2, -0.2, R90),
    at("display", -6.0, -4.8, R90), at("display", -6.0, 5.5), at("display", 7.0, 5.8),
    // Planters at the hall's edges.
    at("planter", -8.0, -4.8, R90), at("planter", 8.15, 3.2, R90),
  ];
}

/**
 * A wing of the lobby: the band along the front glass either side of the hall, between the front pods and the entrance's
 * lounges (rooms.ts lobbyLounges). From the hall outwards: a product plinth by the entrance, a waiting lounge facing the
 * glass, a plinth in a turn, and a planter at the far end. Laid out from the band's inner end, so both wings are one template.
 */
function lobbyWing(z: Zone): Fixture[] {
  const f = z.floor;
  const out = Math.sign(z.x) || 1;
  const inner = z.x - out * (z.w / 2);
  const at = (u: number, dz: number) => [inner + out * u, z.z + dz] as const;
  const [px, pz] = at(1.5, 1.8);
  const [lx, lz] = at(5.0, -1.5);
  const [qx, qz] = at(8.6, -0.7);
  const [gx, gz] = at(11.1, -1.5);
  // The waiting lounge: a sofa facing the glass, a low table a knee's room in front, two armchairs facing back across it.
  const lounge = [fx(f, "sofa", lx, lz), fx(f, "coffeeTable", lx, lz + 1.35), fx(f, "armchair", lx - 0.85, lz + 2.6, R180), fx(f, "armchair", lx + 0.85, lz + 2.6, R180)];
  return [fx(f, "display", px, pz), ...lounge, fx(f, "display", qx, qz, R90), fx(f, "planter", gx, gz, R90)];
}

/** Fixtures of every zone, per zone. Mirrored template: the hub at the right of the ground floor's back row. */
const FURNISHED: readonly { zone: Zone; fixtures: Fixture[] }[] = ZONES.map((z) => ({ zone: z, fixtures: furnish(z, z.id === "f0-hub-r") }));

export const ZONE_FIXTURES: readonly Fixture[] = FURNISHED.flatMap((e) => e.fixtures);

/** The sofas of the lobby's waiting lounges (the same objects as in ZONE_FIXTURES): where waiting visitors sit (scene/life/LobbyVisitorsSeats.ts). */
export const LOBBY_WAIT_SOFAS: readonly Fixture[] = FURNISHED.filter((e) => e.zone.kind === "lobby").flatMap((e) => e.fixtures.filter((f) => f.kind === "sofa"));
