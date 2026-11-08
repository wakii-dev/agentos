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
  /** false: only the rug; the furniture on it is placed by hand in plan.ts FIXTURES (the back-corner libraries, the pantries). */
  fill: boolean;
}

/** Pod columns and rows, as src/demo/layout.ts has them (zones.test.ts asserts they are equal). */
export const GRID_X = [-15, -5, 5, 15] as const;
export const GRID_Z = { back: -7, middle: 2.2, front: 11.4 } as const;
export const CELL_W = 10;
export const CELL_D = 8;
/** A cell's centre: a pod's head sits 2.25 m ahead of the middle of its two rows. */
export const cellAt = (col: 0 | 1 | 2 | 3, row: keyof typeof GRID_Z): { x: number; z: number } => ({ x: GRID_X[col], z: GRID_Z[row] - 2.25 });

/** Rug colours (felt), one per kind of zone: low-key, so people and furniture read first. */
export const ZONE_RUG: Readonly<Record<ZoneKind, string>> = {
  lobby: "#8c8579", cafe: "#6b5a49", collab: "#6a5f4e", hub: "#3e4a5c", library: "#3f5249", storage: "#58585a",
  showroom: "#5a3a36", boardroom: "#34415a", lounge: "#5f5546", focus: "#47505a", window: "#4f5662",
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
  // Ground floor: the welcome lobby under the atrium and round reception, FPT Shop's showroom beside its teams, the café
  // beside the Legal pod, and the back row given to people working together.
  zone("f0-lobby", "lobby", 0, 0, 12.4, 17, 14, false),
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
  inCell("f1-focus", "focus", 1, 0, "front"),
  inCell("f1-lounge", "lounge", 1, 3, "front"),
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
      return lounge(f, x, cz - 1.5, R0);
    case "window":
      return windowSeating(z);
    case "lobby":
      return [];
  }
}

/** Fixtures of every zone. Mirrored template: the hub at the right of the ground floor's back row. */
export const ZONE_FIXTURES: readonly Fixture[] = ZONES.flatMap((z) => furnish(z, z.id === "f0-hub-r"));
