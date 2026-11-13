/**
 * One storey's static architecture as merged geometry (building/batch.ts), in the storey's local space
 * (y = 0 is its walking surface): the structural slab, the curtain wall (floor-to-ceiling glass, mullions
 * that cast long dusk shadows, head and sill rails, the entrance gap and header on the ground floor), the
 * glass balustrade round the atrium void on the upper floors, and the ceiling of the floor in view
 * (a dark coffered soffit open over the atrium, walnut ribs on the lights' grid round each linear light of
 * ceilingPlan.ts, a frosted skylight, a perimeter cove). Two levels of detail: `full` for the floor in view, `shell` (no ceiling, columns
 * folded into the slab, plain glass, no shadows) for a floor seen from further away. The front wall is
 * kept apart because it steps aside for a camera outside the front of the building. Pure.
 */
import * as THREE from "three";
import { CEILING_CLEAR, FLOOR_COUNT, SLAB_T, type FloorIndex, type FloorRect } from "@/engine/levels";
import { CEILING_STRIP_LEN, CEILING_STRIPS_BY_FLOOR } from "../ceilingPlan";
import { COLUMN_XY } from "../floorplan";
import { Batch, pieceAt, type Geometries, type Piece } from "./batch";
import { atriumOpening, FLIGHTS, FLIGHT_W, HALF_D, HALF_W, LIFT, openingAbove, SECTION_Z } from "./plan";

const H = CEILING_CLEAR;
const ENTRANCE_HALF = 2.4;
const MULLION_STEP = 2.3;
const PANE_T = 0.012;
const FRAME = "#3b4260";
const GLASS = "#a9c8f5";
const SLAB_BODY = "#4b4842";
const COLUMN = "#8e867b";
const BALUSTRADE_H = 1.05;
export const COLUMN_SIZE = 0.55;

/**
 * The plate's outline in shape space. A shape lies in x/y; laid flat (`rotateX(-π/2)`) its y becomes
 * -z, so plan depth z is written as -z here. Open over the atrium above the ground floor; cut back
 * along the section line when the tower is shown in section.
 */
export function plateShape(floor: FloorIndex, cut: boolean): THREE.Shape {
  const front = cut ? SECTION_Z : HALF_D;
  const s = new THREE.Shape();
  s.moveTo(-HALF_W, -front);
  s.lineTo(HALF_W, -front);
  s.lineTo(HALF_W, HALF_D);
  s.lineTo(-HALF_W, HALF_D);
  s.closePath();
  // Open over the atrium and round the lift shaft (the car rides through, WALK round 2) above the ground floor.
  const opening = atriumOpening(floor);
  if (opening && !cut) for (const r of [opening, LIFT]) s.holes.push(rectHole(r, -1));
  return s;
}

/** A rectangular hole in shape space; `zSign` −1 when the shape's y is plan −z (a plate laid face-up). */
export function rectHole(r: FloorRect, zSign: 1 | -1): THREE.Path {
  const h = new THREE.Path();
  const [z0, z1] = zSign < 0 ? [-r.maxZ, -r.minZ] : [r.minZ, r.maxZ];
  h.moveTo(r.minX, z0);
  h.lineTo(r.minX, z1);
  h.lineTo(r.maxX, z1);
  h.lineTo(r.maxX, z0);
  h.closePath();
  return h;
}

/** A run of glass from (x0, z0) to (x1, z1): pane, mullions every step, head and sill rails. */
function glassRun(p: Piece, x0: number, z0: number, x1: number, z1: number, endMullions: boolean, lod: "full" | "shell"): void {
  const len = Math.hypot(x1 - x0, z1 - z0);
  if (len < 0.05) return;
  const alongX = Math.abs(x1 - x0) > Math.abs(z1 - z0);
  const cx = (x0 + x1) / 2;
  const cz = (z0 + z1) / 2;
  const size = (t: number, h: number): [number, number, number] => (alongX ? [len, h, t] : [t, h, len]);
  p.box("glass", GLASS, [cx, H / 2, cz], size(PANE_T, H));
  p.box("frame", FRAME, [cx, H - 0.04, cz], size(0.12, 0.08));
  p.box("frame", FRAME, [cx, 0.06, cz], size(0.14, 0.12));
  // The far shell keeps every other mullion: the rhythm reads, the triangles halve.
  const step = lod === "full" ? 1 : 2;
  const n = Math.max(1, Math.round(len / MULLION_STEP));
  for (let i = endMullions ? 0 : 1; i <= (endMullions ? n : n - 1); i += step) {
    const u = i / n;
    p.box("frame", FRAME, [x0 + (x1 - x0) * u, H / 2, z0 + (z1 - z0) * u], [0.09, H, 0.09]);
  }
}

/** The glass guard round the atrium void, with a gap where each flight of the stair arrives or leaves. */
function balustrade(p: Piece, floor: FloorIndex): void {
  const o = atriumOpening(floor);
  if (!o) return;
  const gaps = FLIGHTS.filter((f) => f.from === floor || f.from + 1 === floor).map((f) => {
    const z = f.from === floor ? f.zBottom : f.zTop;
    return { z, x0: f.x - FLIGHT_W / 2 - 0.05, x1: f.x + FLIGHT_W / 2 + 0.05 };
  });
  const edge = (z: number) => {
    const near = gaps.filter((g) => Math.abs(g.z - z) < 1.2).sort((a, b) => a.x0 - b.x0);
    let x = o.minX;
    const spans: [number, number][] = [];
    for (const g of near) { if (g.x0 > x) spans.push([x, g.x0]); x = Math.max(x, g.x1); }
    if (x < o.maxX) spans.push([x, o.maxX]);
    for (const [a, b] of spans) rail(p, a, z, b, z);
  };
  edge(o.minZ);
  edge(o.maxZ);
  rail(p, o.minX, o.minZ, o.minX, o.maxZ);
  rail(p, o.maxX, o.minZ, o.maxX, o.maxZ);
}

function rail(p: Piece, x0: number, z0: number, x1: number, z1: number): void {
  const len = Math.hypot(x1 - x0, z1 - z0);
  if (len < 0.1) return;
  const alongX = Math.abs(x1 - x0) > Math.abs(z1 - z0);
  const at = (y: number): [number, number, number] => [(x0 + x1) / 2, y, (z0 + z1) / 2];
  const size = (t: number, h: number): [number, number, number] => (alongX ? [len, h, t] : [t, h, len]);
  p.box("glass", "#cfe0f5", at(BALUSTRADE_H / 2 + 0.04), size(0.014, BALUSTRADE_H - 0.04));
  // A pale stone handrail (look-2: the steel one crossed the foot of the lowered default view as a dark stripe).
  p.box("stone", "#c4beb8", at(BALUSTRADE_H + 0.02), size(0.06, 0.04), 0.012);
  p.box("frame", FRAME, at(0.03), size(0.08, 0.06));
}

export interface StoreyGeometry {
  /** Slab body, back and side walls, balustrade, columns (shell), ceiling: always drawn. */
  main: Geometries;
  /** The front wall: hidden while the camera is outside the front of the building. */
  front: Geometries;
  /** The ceiling of a floor in full view (hidden once the camera rises above it), its atrium opening capped by the skylight. */
  ceiling: Geometries;
  /**
   * The same ceiling with the opening left open, for a floor with another drawn above it (the intro, the tower whole): the
   * atrium is seen up through it. `null` where there is no floor above or no opening (the top floor, a cut floor, a shell).
   */
  ceilingOpen: Geometries | null;
}

/** Is the atrium opening in `floor`'s ceiling capped by the skylight? Under the roof always; below, only when the floor above is not drawn. */
export function ceilingCapped(floor: FloorIndex, floorAboveDrawn: boolean): boolean {
  return floor === FLOOR_COUNT - 1 || !floorAboveDrawn;
}

export function storeyGeometry(floor: FloorIndex, cut: boolean, lod: "full" | "shell"): StoreyGeometry {
  const main = new Batch();
  const front = new Batch();
  const ceiling = new Batch();
  const m = pieceAt(main, 0, 0);
  const f = pieceAt(front, 0, 0);
  // Structural slab under the walking surface (the stone top is building/Slab.tsx on a full floor).
  const body = new THREE.ExtrudeGeometry(plateShape(floor, cut), { depth: SLAB_T - (lod === "full" ? 0.004 : 0), bevelEnabled: false, curveSegments: 1 }).rotateX(-Math.PI / 2);
  m.part("concrete", lod === "full" ? SLAB_BODY : "#6b675f", body, [0, -SLAB_T + 0.002, 0]);
  body.dispose();
  const zFront = cut ? SECTION_Z : HALF_D;
  glassRun(m, -HALF_W, -HALF_D, HALF_W, -HALF_D, true, lod);
  glassRun(m, -HALF_W, -HALF_D, -HALF_W, zFront, false, lod);
  glassRun(m, HALF_W, -HALF_D, HALF_W, zFront, false, lod);
  if (!cut) {
    if (floor === 0) {
      glassRun(f, -HALF_W, HALF_D, -ENTRANCE_HALF, HALF_D, true, lod);
      glassRun(f, ENTRANCE_HALF, HALF_D, HALF_W, HALF_D, true, lod);
      f.box("frame", FRAME, [0, H - 0.25, HALF_D], [ENTRANCE_HALF * 2 + 0.3, 0.5, 0.16]);
    } else {
      glassRun(f, -HALF_W, HALF_D, HALF_W, HALF_D, true, lod);
    }
    if (floor > 0) balustrade(m, floor);
  }
  // A shell floor's columns are part of its structure; a full floor's fade for the view (Storey.tsx).
  if (lod === "shell") for (const [x, z] of COLUMN_XY) if (!cut || z < SECTION_Z) m.box("concrete", COLUMN, [x, H / 2, z], [COLUMN_SIZE, H, COLUMN_SIZE]);
  if (lod === "full") ceilingParts(pieceAt(ceiling, 0, 0), floor, cut);
  let ceilingOpen: Geometries | null = null;
  if (lod === "full" && !cut && floor < FLOOR_COUNT - 1) {
    const open = new Batch();
    ceilingParts(pieceAt(open, 0, 0), floor, cut, false);
    ceilingOpen = open.build();
  }
  return { main: main.build(), front: front.build(), ceiling: ceiling.build(), ceilingOpen };
}

/** The soffit outline, open over the atrium; shape y = plan z (laid face-down by `rotateX(π/2)`). */
export function soffitShape(floor: FloorIndex, cut: boolean): THREE.Shape {
  const front = cut ? SECTION_Z : HALF_D;
  const s = new THREE.Shape();
  s.moveTo(-HALF_W, -HALF_D);
  s.lineTo(HALF_W, -HALF_D);
  s.lineTo(HALF_W, front);
  s.lineTo(-HALF_W, front);
  s.closePath();
  // Open over the atrium (capped by the skylight) and, under another floor, round the lift shaft.
  if (!cut) s.holes.push(rectHole(openingAbove(floor), 1));
  if (!cut && floor < FLOOR_COUNT - 1) s.holes.push(rectHole(LIFT, 1));
  return s;
}

const STRIP_GEO = new THREE.PlaneGeometry(CEILING_STRIP_LEN, 0.1).rotateX(Math.PI / 2);
const HALO_GEO = new THREE.PlaneGeometry(5.4, 1.5).rotateX(Math.PI / 2);
const SKY_GEO = new THREE.PlaneGeometry(1, 1).rotateX(Math.PI / 2);
/** Glazing bars across the atrium's skylight. */
const SKYLIGHT_BAR_PITCH_M = 2.4;
/**
 * look-2 (art-director review against the owner's bar, tmp/le-hero-r3/01): the ceiling read as one flat, washed cream band,
 * brighter than the sunset windows under it, over a third of the lowered default view. The bar's ceiling is dark, with only
 * thin warm accents. So the soffit is a dark warm plaster with a faint self-light (finishes.ts), the coffers'
 * ribs and the skylight's bars are dark walnut, and the light is only what hangs from it: the linear strips and their halos.
 * The backlit recess that filled each coffer (T-14) is gone; the skylight is the dusk sky, dim and cool, not a pale sheet.
 */
const SKYLIGHT_BAR = "#6b4d36";
const SOFFIT = "#3a3431";
/** The coffers' ribs: depth, width, colour (walnut). */
const RIB_D = 0.16;
const RIB_W = 0.1;
const RIB = "#6b4d36";
/**
 * The frosted skylight over the atrium: the dusk sky through it, dim and cool (glow is not tone-mapped). final-fix review
 * (intro 02, the lobby): at #3b4058 × 0.32 it read from three floors down as a flat dark hole in the ceiling; a dusk blue
 * lit panel, about a fifth of the "cold bright patch" of LOOK R2B (#c9d6ea × 0.8) and still far from the tan sheet of look-2.
 */
const SKYLIGHT = "#59648c";
const SKYLIGHT_GAIN = 0.4;
/** The soft halo round each linear strip on the soffit (additive, under the bloom threshold). */
const HALO_GAIN = 0.2;

/**
 * The coffered ceiling (T-14, owner: the ceiling was 27 % of the default view and read as a flat dead band):
 * ribs on the lights' own grid (ceilingPlan.ts: a strip every 5 m across, every 3 m deep), so each strip hangs in
 * the middle of its coffer. Merged into the ceiling's existing finish (soffit): no light source, no draw call.
 * Ribs stop at the soffit's openings (the atrium, the lift shaft), like the baffles they replace.
 */
export function cofferGrid(strips: readonly (readonly [number, number])[]): { xs: number[]; zs: number[] } {
  const uniq = (v: number[]) => [...new Set(v.map((n) => +n.toFixed(3)))].sort((a, b) => a - b);
  const mids = (v: number[]) => v.slice(1).map((n, i) => (n + v[i]) / 2);
  const xs = uniq(strips.map(([x]) => x));
  const zs = uniq(strips.map(([, z]) => z));
  return { xs: mids(xs), zs: mids(zs) };
}

const swapXZ = (r: FloorRect): FloorRect => ({ minX: r.minZ, maxX: r.maxZ, minZ: r.minX, maxZ: r.maxX });

function coffers(c: Piece, floor: FloorIndex, front: number, holes: readonly FloorRect[]): void {
  const { xs, zs } = cofferGrid(CEILING_STRIPS_BY_FLOOR[floor]);
  const xLo = -HALF_W + 0.4, xHi = HALF_W - 0.4, zLo = -HALF_D + 0.4, zHi = front - 0.4;
  // Ribs along x at each z line, along z at each x line, broken where the soffit is open.
  for (const z of zs.filter((v) => v > zLo && v < zHi)) {
    for (const [a, b] of spansAround(xLo, xHi, holes.filter((r) => z > r.minZ - RIB_W && z < r.maxZ + RIB_W))) c.box("soffit", RIB, [(a + b) / 2, H - RIB_D / 2, z], [b - a, RIB_D, RIB_W]);
  }
  for (const x of xs.filter((v) => v > xLo && v < xHi)) {
    for (const [a, b] of spansAround(zLo, zHi, holes.filter((r) => x > r.minX - RIB_W && x < r.maxX + RIB_W).map(swapXZ))) c.box("soffit", RIB, [x, H - RIB_D / 2, (a + b) / 2], [RIB_W, RIB_D, b - a]);
  }
}

/** The parts of [x0, x1] outside the given rectangles' x ranges, in order. */
export function spansAround(x0: number, x1: number, holes: readonly FloorRect[]): [number, number][] {
  const out: [number, number][] = [];
  let x = x0;
  for (const r of [...holes].sort((a, b) => a.minX - b.minX)) {
    if (r.minX > x) out.push([x, Math.min(r.minX, x1)]);
    x = Math.max(x, r.maxX);
  }
  if (x < x1) out.push([x, x1]);
  return out.filter(([a, b]) => b - a > 0.05);
}

/** The ceiling: no light sources (the strips, cove and skylight are emissive; the halos additive). `capped`: the atrium opening is closed by the skylight. */
function ceilingParts(c: Piece, floor: FloorIndex, cut: boolean, capped = true): void {
  const front = cut ? SECTION_Z : HALF_D;
  const soffit = new THREE.ShapeGeometry(soffitShape(floor, cut), 1).rotateX(Math.PI / 2);
  // The soffit (look-2: dark, see SOFFIT). The ribs hang from it, so they stop at its openings: one used to run
  // across the skylight 0.7 m over the default camera, a dark beam through the top of the frame.
  c.part("soffit", SOFFIT, soffit, [0, H, 0]);
  soffit.dispose();
  const holes = cut ? [] : [openingAbove(floor), ...(floor < FLOOR_COUNT - 1 ? [LIFT] : [])];
  coffers(c, floor, front, holes);
  for (const [x, z] of CEILING_STRIPS_BY_FLOOR[floor]) {
    if (z >= front - 0.5) continue;
    c.part("glow", "#fff0dc", STRIP_GEO, [x, H - 0.2, z], [0, 0, 0], [1, 1, 1], 1.3);
    // In section the ceiling is seen from the street at a grazing angle: the halos would not show, and cost a draw call.
    if (!cut) c.part("halo", "#ffe9cf", HALO_GEO, [x, H - 0.21, z], [0, 0, 0], [1, 1, 1], HALO_GAIN);
  }
  const d = front + HALF_D;
  c.box("glow", "#ffe2c0", [0, H - 0.1, -HALF_D + 0.35], [HALF_W * 2 - 0.7, 0.05, 0.1], 0, [0, 0, 0], 0.72);
  if (!cut) c.box("glow", "#ffe2c0", [0, H - 0.1, HALF_D - 0.35], [HALF_W * 2 - 0.7, 0.05, 0.1], 0, [0, 0, 0], 0.72);
  for (const x of [-HALF_W + 0.35, HALF_W - 0.35]) c.box("glow", "#ffe2c0", [x, H - 0.1, -HALF_D + d / 2], [0.1, 0.05, d - 0.7], 0, [0, 0, 0], 0.72);
  if (cut) {
    // The top floor in section has no slab above it to close the cut, as the floors below have: a cut band
    // through its ceiling's edge, the depth of a slab, so the dollhouse view shows three closed rooms (polish
    // after Gate 6B: its ceiling ended in nothing and read as missing). Within the storey's own height.
    if (floor === FLOOR_COUNT - 1) c.box("soffit", SLAB_BODY, [0, H - SLAB_T / 2 + 0.03, front - 0.2], [HALF_W * 2, SLAB_T, 0.4]);
    return;
  }
  const sky = openingAbove(floor);
  const w = sky.maxX - sky.minX;
  const dz = sky.maxZ - sky.minZ;
  // A cove of light round the opening, like the one round the perimeter: the soffit next to it has no
  // strips (ceilingPlan.ts keeps them 1.9 m clear) and read as a dark band under the skylight.
  const cx = (sky.minX + sky.maxX) / 2;
  const cz = (sky.minZ + sky.maxZ) / 2;
  for (const z of [sky.minZ - 0.2, sky.maxZ + 0.2]) c.box("glow", "#ffe2c0", [cx, H - 0.06, z], [w + 0.4, 0.04, 0.08], 0, [0, 0, 0], 0.72);
  for (const x of [sky.minX - 0.2, sky.maxX + 0.2]) c.box("glow", "#ffe2c0", [x, H - 0.06, cz], [0.08, 0.04, dz + 0.4], 0, [0, 0, 0], 0.72);
  // The opening stays open while the floor above is drawn: the atrium seen up through it (final-fix review, intro 02:
  // the lobby's cap closed the void under floors 1 and 2 in a flat navy sheet with bars over nothing, "a void in the ceiling").
  if (!capped) return;
  // Frosted skylight over the atrium, framed by timber bars: the dusk sky without a light source (LOOK R2B: at
  // #c9d6ea × 0.8 it read as a cold bright patch; look-2: at #efd6b4 × 0.42 as a pale tan sheet over the default view).
  c.part("glow", SKYLIGHT, SKY_GEO, [cx, H + 0.02, cz], [0, 0, 0], [w, 1, dz], SKYLIGHT_GAIN);
  // Slim glazing bars every 2.4 m (polish after Gate 6B: 6 cm bars every 1.2 m, just over the default camera, read
  // as heavy beams across the top of the frame).
  for (let z = sky.minZ; z <= sky.maxZ + 1e-6; z += SKYLIGHT_BAR_PITCH_M) c.box("soffit", SKYLIGHT_BAR, [(sky.minX + sky.maxX) / 2, H - 0.02, z], [w, 0.035, 0.035]);
  // T-14: bars across as well, so the skylight reads as a glazed lantern of square panes, not one flat pale
  // sheet over the default camera (its top band). Same finish, same draw call.
  for (let x = sky.minX + SKYLIGHT_BAR_PITCH_M; x < sky.maxX - 0.3; x += SKYLIGHT_BAR_PITCH_M) c.box("soffit", SKYLIGHT_BAR, [x, H - 0.02, (sky.minZ + sky.maxZ) / 2], [0.035, 0.035, dz]);
}
