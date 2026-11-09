/**
 * Where free staff go when they leave their desk (office-life slice), read from the layout data and nothing else: the
 * stools round every collaboration table, the front of every pantry counter, the sides of every stand table and of every
 * product display, on each floor's own plan (building/plan.ts FIXTURES, the same list the renderer draws and routes steer
 * round). A spot belongs to the zone its fixture stands in (building/zones.ts): the café and collaboration zones are the
 * ones the density review found unused, so the planner fills them first, and the lobby's displays next. No floor is
 * special-cased. Pure.
 *
 *   spotsOn(floor, boxes)  every usable spot on the floor, in plan order
 *
 * A spot is usable only where a person can stand up and step out without touching anything (its approach point is
 * clear of every obstacle on the floor by a body's half width and a little more), and, on the floors the tower in section cuts back
 * (floors 1 and 2), only on one side of the section line, so nobody ever stands where that view draws no floor.
 */
import type { FloorIndex } from "@/engine/levels";
import { blockedAt, BODY_RADIUS, type Box, type P2 } from "../floorplan";
import { fixtureRect, fixturesOn, SECTION_Z, type Fixture } from "../building/plan";
import { zonesOn, type Zone, type ZoneKind } from "../building/zones";

/** What one does there: sit at a stool and work on the laptop, stand at a table, at a pantry's counter, or at a product display. */
export type SpotKind = "seat" | "stand" | "counter" | "display";

/** Which side of the section line a point is on (floors 1 and 2); the ground floor is never cut. */
export type Side = "front" | "back" | "any";

export interface Spot {
  /** "<floor>:<fixture index on the floor>:<n>". */
  id: string;
  floor: FloorIndex;
  kind: SpotKind;
  /** The zone its fixture stands in (building/zones.ts), else null; `zoneId` that zone's id. */
  zone: ZoneKind | null;
  zoneId: string | null;
  /** The fixture it belongs to: people at the same one keep each other company. */
  fixture: string;
  /** Where the person is while there (a seat: the hips, as at a desk chair). */
  at: P2;
  /** Their facing there, world yaw: forward = (sin yaw, cos yaw). */
  yaw: number;
  /** Where the walk ends: beside the stool, or the spot itself when standing. */
  approach: P2;
  /** What they look at when alone there (the counter, the table's centre); null at a seat. */
  look: P2 | null;
  /** A seat with a laptop open in front of it. */
  laptop: boolean;
  side: Side;
}

/** Room beyond a body's half width round a standing person (a stand table) and at an approach point. */
export const ROOM_M = 0.12;
/** An approach point must be this clear of every obstacle: walkable (BODY_RADIUS) with a little to spare. */
const APPROACH_CLEAR_M = BODY_RADIUS + 0.03;
/** A body this far from the section line is wholly on one side of it. */
export const SECTION_MARGIN_M = 0.5;

/** Collaboration table (building/pieces/workplace.ts collabTable): stools at x −1.1, 0, 1.1 and z ±0.78, laptops before three. */
const STOOLS_X = [-1.1, 0, 1.1] as const;
const STOOL_Z = 0.78;
/** The stool's cushion top (workplace.ts stool: 0.06 m thick at 0.5 m), higher than a desk chair's: the sitter is raised onto it. */
export const STOOL_SEAT_Y = 0.53;
/** The hips sit this far behind the stool's centre, as at a desk chair (the seat cushion is 0.1 m ahead of the chair's position). */
const HIPS_BACK_M = 0.1;
/** Stools with a laptop in front: (x, side of the table). */
const LAPTOP_SEATS: readonly (readonly [number, 1 | -1])[] = [[-1.1, 1], [0, -1], [1.1, 1]];
/** A pantry (furniture.ts pantry): the front counter runs to local z 1.25; people stand along it. */
const COUNTER_X = [-1, 0, 1] as const;
const COUNTER_FRONT_Z = 1.25;
/** Stand table radius (furniture.ts standTable). */
const STAND_TABLE_R = 0.45;
/** Product display (workplace.ts display): its footprint's half depth (plan.ts FOOTPRINT) and where its laptops are. */
const DISPLAY_HALF_D = 0.5;
const DISPLAY_X = [-0.75, 0.75] as const;

/** Fixture-local (+z = its front) → plan, as kit.ts `lounge` turns its pieces. */
function local(f: Fixture, lx: number, lz: number): P2 {
  const c = Math.cos(f.ry);
  const s = Math.sin(f.ry);
  return [f.x + lx * c + lz * s, f.z - lx * s + lz * c];
}

export function sideOf(floor: FloorIndex, z: number): Side | null {
  if (floor === 0) return "any";
  if (z < SECTION_Z - SECTION_MARGIN_M) return "back";
  if (z > SECTION_Z + SECTION_MARGIN_M) return "front";
  return null;
}

function zoneOf(floor: FloorIndex, f: Fixture): Zone | null {
  for (const z of zonesOn(floor)) if (Math.abs(f.x - z.x) <= z.w / 2 && Math.abs(f.z - z.z) <= z.d / 2) return z;
  return null;
}

function candidates(f: Fixture, key: string): Omit<Spot, "id" | "floor" | "zone" | "zoneId" | "side">[] {
  if (f.kind === "collabTable") {
    return STOOLS_X.flatMap((sx) => ([1, -1] as const).map((sz) => ({
      kind: "seat" as const, fixture: key,
      at: local(f, sx, sz * (STOOL_Z + HIPS_BACK_M)),
      yaw: f.ry + (sz > 0 ? Math.PI : 0),
      // Beside the stool, just clear of the table's footprint (plan.ts FOOTPRINT, hz 0.95): from there one sits down onto it.
      approach: local(f, sx, sz * (STOOL_Z + HIPS_BACK_M + 0.5)),
      look: null,
      laptop: LAPTOP_SEATS.some(([x, s]) => x === sx && s === sz),
    })));
  }
  if (f.kind === "pantry") {
    const z = COUNTER_FRONT_Z + BODY_RADIUS + 0.06;
    return COUNTER_X.map((x) => ({ kind: "counter" as const, fixture: key, at: local(f, x, z), yaw: f.ry + Math.PI, approach: local(f, x, z), look: local(f, x, 0.6), laptop: false }));
  }
  if (f.kind === "standTable") {
    const r = STAND_TABLE_R + BODY_RADIUS + ROOM_M;
    const centre: P2 = [f.x, f.z];
    // Two people across the table from each other, along whichever axis has room (x first).
    return [[1, 0], [-1, 0], [0, 1], [0, -1]].map(([dx, dz]) => {
      const at: P2 = [f.x + dx * r, f.z + dz * r];
      return { kind: "stand" as const, fixture: key, at, yaw: Math.atan2(centre[0] - at[0], centre[1] - at[1]), approach: at, look: centre, laptop: false };
    });
  }
  if (f.kind === "display") {
    // A product display (workplace.ts display): a laptop on each side at x ±0.75, to try or to tidy, from the front or the back.
    const z = DISPLAY_HALF_D + BODY_RADIUS + 0.06;
    return DISPLAY_X.flatMap((x) => ([1, -1] as const).map((s) => ({ kind: "display" as const, fixture: key, at: local(f, x, s * z), yaw: f.ry + (s > 0 ? Math.PI : 0), approach: local(f, x, s * z), look: local(f, x, 0), laptop: false })));
  }
  return [];
}

const memo = new WeakMap<Box[], Spot[]>();

/** The floor's obstacles without the fixture's own footprint (floorObstacles boxes it as an axis box over its rect). */
function othersThan(boxes: Box[], f: Fixture): Box[] {
  const r = fixtureRect(f);
  const cx = (r.minX + r.maxX) / 2;
  const cz = (r.minZ + r.maxZ) / 2;
  return boxes.filter((b) => !(b.yaw === 0 && Math.abs(b.x - cx) < 1e-6 && Math.abs(b.z - cz) < 1e-6 && Math.abs(b.hx - (r.maxX - r.minX) / 2) < 1e-6 && Math.abs(b.hz - (r.maxZ - r.minZ) / 2) < 1e-6));
}

/** Every usable spot on `floor`, judged against the floor's obstacles `boxes` (floorplan.floorObstacles). Memoised per array. */
export function spotsOn(floor: FloorIndex, boxes: Box[]): Spot[] {
  const hit = memo.get(boxes);
  if (hit) return hit;
  const out: Spot[] = [];
  fixturesOn(floor).forEach((f, i) => {
    const key = `${floor}:${i}`;
    const zone = zoneOf(floor, f);
    const near = candidates(f, key);
    if (near.length === 0) return;
    // Walkable to, and with room round the body there from everything but the fixture itself (a stool squeezed between two
    // tables is no place to sit).
    const others = othersThan(boxes, f);
    let found = near.filter((c) => !blockedAt(c.approach[0], c.approach[1], boxes, APPROACH_CLEAR_M) && !blockedAt(c.approach[0], c.approach[1], others, BODY_RADIUS + ROOM_M));
    // A stand table keeps only a pair facing each other across it.
    if (f.kind === "standTable") {
      const pair = [found.filter((c) => c.at[1] === f.z), found.filter((c) => c.at[0] === f.x)].find((p) => p.length === 2);
      found = pair ?? found.slice(0, 1);
    }
    found.forEach((c, n) => {
      const side = sideOf(floor, c.at[1]);
      const sideOfApproach = sideOf(floor, c.approach[1]);
      if (!side || side !== sideOfApproach) return;
      out.push({ ...c, id: `${key}:${n}`, floor, zone: zone?.kind ?? null, zoneId: zone?.id ?? null, side });
    });
  });
  memo.set(boxes, out);
  return out;
}
