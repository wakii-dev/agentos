/**
 * The pieces of the workplace zones (building/zones.ts): a glass meeting room, a collaboration table, a mobile
 * whiteboard, file storage, a retail display and a service counter, plus the rug each zone lies on. Built for a
 * floor full of them: plain boxes and low-segment cylinders instead of bevelled shapes, so a whole floor of zones
 * stays a few thousand triangles and every part lands in a merged finish (building/batch.ts), no draw call of its
 * own. Each piece is built in its local space (x across, y up, z forward = the way it faces) inside its footprint
 * (plan.ts FOOTPRINT). Pure.
 */
import type { Batch, Piece } from "../batch";
import { ROOM_GLASS } from "./glass";
import { pieceAt } from "../batch";
import type { Zone } from "../zones";
import { ZONE_RUG } from "../zones";
import { FABRIC } from "./furniture";

const GLASS = ROOM_GLASS;
const FRAME = "#3b4260";
const BLACK = "#25272c";
const STEEL = "#9aa0aa";
const OAK = "#e6d3b5";
const STONE = "#e4dfd6";
const SEATS = [FABRIC.warm, FABRIC.teal, FABRIC.rust, FABRIC.sage, FABRIC.charcoal, FABRIC.oat] as const;

/** A task chair facing +z, in plain boxes: seat, back, post, star base. */
export function taskChair(p: Piece, color: string): void {
  p.box("fabric", color, [0, 0.46, 0.02], [0.46, 0.07, 0.46]);
  p.box("fabric", color, [0, 0.74, -0.2], [0.44, 0.44, 0.06], 0, [-0.1, 0, 0]);
  p.cyl("metal", STEEL, [0, 0.24, 0.02], 0.022, 0.022, 0.4, 6);
  p.cyl("metal", STEEL, [0, 0.03, 0.02], 0.26, 0.26, 0.03, 8);
}

/** A stool: round seat on a post and a foot ring. */
function stool(p: Piece, x: number, z: number, color: string): void {
  p.cyl("leather", color, [x, 0.5, z], 0.19, 0.19, 0.06, 10);
  p.cyl("metal", STEEL, [x, 0.25, z], 0.02, 0.02, 0.46, 6);
  p.cyl("metal", STEEL, [x, 0.02, z], 0.17, 0.17, 0.02, 10);
}

/** An open laptop on the surface at `y`, screen towards -z (the person sits at +z, so it faces them), lit. */
function laptop(p: Piece, x: number, y: number, z: number, turn = 0): void {
  const l = p.child([x, y, z], turn);
  l.box("metal", "#8a8f99", [0, 0.008, 0], [0.32, 0.016, 0.22]);
  l.box("metal", "#2b2e35", [0, 0.115, -0.12], [0.32, 0.21, 0.01], 0, [-0.22, 0, 0]);
  l.box("screen", "#ffffff", [0, 0.117, -0.113], [0.29, 0.18, 0.004], 0, [-0.22, 0, 0], 1.05);
}

/**
 * Glass meeting room, 5.4 x 3.8 m, door in the middle of the front (+z): glass on four sides in a dark frame with
 * a frosted band at eye height, a table for eight and a wall display. Open above, like the back-centre room (rooms.ts
 * meetingRoom), and like it with no pendant (look-2: it crossed the display from every view above the room's eye height).
 */
export function glassRoom(p: Piece, seed = 0): void {
  const W = 5.4, D = 3.8, H = 2.9, door = 1.0, side = (W - door) / 2;
  p.box("glass", GLASS, [0, H / 2, -D / 2], [W, H, 0.02]);
  for (const sx of [-1, 1]) {
    p.box("glass", GLASS, [sx * W / 2, H / 2, 0], [0.02, H, D]);
    p.box("glass", GLASS, [sx * (door / 2 + side / 2), H / 2, D / 2], [side, H, 0.02]);
    p.box("felt", "#dde3ee", [sx * W / 2, 1.35, 0], [0.026, 0.3, D - 0.2]);
    p.box("felt", "#dde3ee", [sx * (door / 2 + side / 2), 1.35, D / 2], [side - 0.1, 0.3, 0.026]);
  }
  p.box("felt", "#dde3ee", [0, 1.35, -D / 2], [W - 0.2, 0.3, 0.026]);
  for (const zz of [-D / 2, D / 2]) p.box("frame", FRAME, [0, H, zz], [W + 0.1, 0.08, 0.08]);
  for (const sx of [-1, 1]) p.box("frame", FRAME, [sx * W / 2, H, 0], [0.08, 0.08, D + 0.1]);
  for (const sx of [-1, 1]) for (const sz of [-1, 1]) p.box("frame", FRAME, [sx * W / 2, H / 2, sz * D / 2], [0.1, H, 0.1]);
  for (const sx of [-1, 1]) p.box("frame", FRAME, [sx * door / 2, H / 2, D / 2], [0.06, H, 0.06]);
  p.box("wood", OAK, [0, 0.74, 0], [3.0, 0.05, 1.05], 0.01);
  for (const sx of [-1, 1]) p.box("metal", "#1b2036", [sx * 1.25, 0.36, 0], [0.08, 0.72, 0.8]);
  for (let i = 0; i < 3; i++) for (const sz of [-1, 1]) taskChair(p.child([-1.0 + i, 0, sz * 0.88], sz > 0 ? Math.PI : 0), SEATS[(seed + i + (sz > 0 ? 3 : 0)) % SEATS.length]);
  for (const sx of [-1, 1]) taskChair(p.child([sx * 1.85, 0, 0], sx > 0 ? -Math.PI / 2 : Math.PI / 2), SEATS[(seed + 2) % SEATS.length]);
  laptop(p, -0.9, 0.765, 0.15);
  laptop(p, 0.6, 0.765, -0.15, Math.PI);
  p.cyl("stone", "#d9d4ca", [0.1, 0.8, 0.05], 0.05, 0.05, 0.1, 8);
  p.box("metal", "#0d1020", [0, 1.65, -D / 2 + 0.06], [2.7, 1.5, 0.06]);
  p.box("screen", "#ffffff", [0, 1.65, -D / 2 + 0.095], [2.55, 1.38, 0.005], 0, [0, 0, 0], 1.1);
}

/** Collaboration table, 3.8 x 1.8 m: a long oak top on four posts, six stools, three open laptops, a notebook and a mug. */
export function collabTable(p: Piece, seed = 0): void {
  p.box("wood", OAK, [0, 0.74, 0], [3.6, 0.05, 1.2], 0.01);
  for (const sx of [-1, 1]) for (const sz of [-1, 1]) p.cyl("metal", BLACK, [sx * 1.6, 0.36, sz * 0.46], 0.025, 0.025, 0.72, 6);
  for (let i = 0; i < 3; i++) for (const sz of [-1, 1]) stool(p, -1.1 + i * 1.1, sz * 0.78, SEATS[(seed + i + (sz > 0 ? 2 : 0)) % SEATS.length]);
  laptop(p, -1.1, 0.765, 0.28);
  laptop(p, 0.1, 0.765, -0.28, Math.PI);
  laptop(p, 1.2, 0.765, 0.3);
  p.box("leather", "#a9603c", [0.6, 0.775, 0.1], [0.2, 0.02, 0.28], 0, [0, 0.3, 0]);
  p.cyl("stone", "#e9e6df", [-0.3, 0.8, -0.1], 0.04, 0.035, 0.09, 8);
}

/** Mobile whiteboard, 1.6 x 0.5 m: a steel frame on two feet and a tray, notes in four colours and a scribbled plan. */
export function whiteboard(p: Piece): void {
  p.box("stone", "#f4f6fa", [0, 1.4, 0], [1.5, 1.0, 0.03]);
  for (const sx of [-1, 1]) p.box("metal", STEEL, [sx * 0.76, 1.4, 0], [0.03, 1.04, 0.05]);
  for (const sy of [-1, 1]) p.box("metal", STEEL, [0, 1.4 + sy * 0.51, 0], [1.56, 0.03, 0.05]);
  for (const sx of [-1, 1]) {
    p.box("metal", BLACK, [sx * 0.7, 0.45, 0], [0.04, 0.9, 0.04]);
    p.box("metal", BLACK, [sx * 0.7, 0.03, 0], [0.06, 0.06, 0.5]);
  }
  p.box("metal", STEEL, [0, 0.88, 0.07], [1.0, 0.03, 0.1]);
  const notes = ["#f6d365", "#8fd3a4", "#f19a8a", "#8ab6e8"];
  notes.forEach((c, i) => p.box("fabric", c, [-0.5 + i * 0.32, 1.55 - (i % 2) * 0.22, 0.02], [0.14, 0.14, 0.006]));
  p.box("fabric", "#3a5aa8", [0.2, 1.2, 0.019], [0.9, 0.012, 0.004], 0, [0, 0, 0.12]);
  p.box("fabric", "#c0463a", [-0.1, 1.05, 0.019], [0.5, 0.012, 0.004], 0, [0, 0, -0.1]);
}

/**
 * File storage, 3.0 x 0.6 m, 2.0 m tall: two steel cabinets with four drawers each and, between them, an open
 * shelf of binders in many colours, boxes on top.
 */
export function storage(p: Piece, seed = 0): void {
  const body = "#9aa3ad";
  for (const [i, sx] of [-1, 1].entries()) {
    p.box("concrete", body, [sx * 1.0, 0.98, 0], [1.0, 1.96, 0.56]);
    for (let d = 0; d < 4; d++) {
      p.box("frame", "#6c7580", [sx * 1.0, 0.25 + d * 0.48, 0.285], [0.9, 0.42, 0.012]);
      p.box("metal", STEEL, [sx * 1.0, 0.38 + d * 0.48, 0.3], [0.3, 0.025, 0.02]);
    }
    p.box("fabric", [FABRIC.oat, FABRIC.sage][(seed + i) % 2], [sx * 1.0 - 0.2, 2.1, 0], [0.4, 0.22, 0.3]);
    p.box("fabric", FABRIC.rust, [sx * 1.0 + 0.22, 2.07, 0], [0.34, 0.16, 0.28]);
  }
  p.box("wood", OAK, [0, 0.98, -0.2], [1.0, 1.96, 0.04]);
  for (const sx of [-1, 1]) p.box("wood", OAK, [sx * 0.49, 0.98, 0], [0.03, 1.96, 0.56]);
  const spines = ["#7a2f2a", "#2f3a4a", "#c9b38a", "#3f5a46", "#d6d0c4", "#8a5a2c", "#1f2430"];
  for (let s = 0; s < 5; s++) {
    const y = 0.06 + s * 0.4;
    p.box("wood", OAK, [0, y, 0], [0.98, 0.025, 0.54]);
    for (let b = 0; b < 8; b++) p.box("leather", spines[(b * 3 + s + seed) % spines.length], [-0.4 + b * 0.115, y + 0.17, 0.05], [0.075, 0.3, 0.34]);
  }
}

/** Retail display table, 2.2 x 1.0 m: a pale stone top on an oak plinth, four open laptops and a row of phones on stands. */
export function display(p: Piece): void {
  p.box("wood", OAK, [0, 0.4, 0], [2.0, 0.8, 0.84], 0.015);
  p.box("stone", STONE, [0, 0.82, 0], [2.2, 0.04, 1.0], 0.01);
  p.box("glow", "#ffb36b", [0, 0.05, 0.43], [1.9, 0.02, 0.01], 0, [0, 0, 0], 1.2);
  [-0.75, 0.75].forEach((x) => { laptop(p, x, 0.84, -0.12); laptop(p, x, 0.84, 0.3, Math.PI); });
  for (const x of [-0.25, 0, 0.25]) {
    p.box("metal", "#1b1e26", [x, 0.93, 0.12], [0.07, 0.14, 0.012], 0, [-0.25, 0, 0]);
    p.box("screen", "#ffffff", [x, 0.935, 0.126], [0.06, 0.12, 0.004], 0, [-0.25, 0, 0], 1.05);
  }
}

/**
 * Service counter, 4.0 x 0.9 m: an oak body with a stone top and a lit accent band, two terminals, and behind it a
 * promotion display. `seed` picks the accent (0 FPT Shop orange, 1 Long Châu green).
 */
export function counter(p: Piece, seed = 0): void {
  const accent = seed % 2 === 0 ? "#ff8a3d" : "#2fb67c";
  p.box("wood", "#ffffff", [0, 0.5, 0.05], [4.0, 1.0, 0.62], 0.02);
  p.box("stone", STONE, [0, 1.03, 0.08], [4.1, 0.05, 0.78], 0.012);
  p.box("glow", accent, [0, 0.1, 0.37], [3.8, 0.04, 0.012], 0, [0, 0, 0], 1.4);
  for (const x of [-1.0, 1.0]) {
    p.box("metal", "#1b1e26", [x, 1.2, 0.0], [0.4, 0.3, 0.025], 0, [-0.15, 0, 0]);
    p.box("screen", "#ffffff", [x, 1.2, 0.015], [0.36, 0.26, 0.004], 0, [-0.15, 0, 0], 1.05);
    p.box("metal", "#1b1e26", [x, 1.09, 0.0], [0.05, 0.1, 0.05]);
  }
  p.box("wood", "#ffffff", [0, 1.4, -0.38], [3.8, 2.8, 0.06], 0.01);
  p.box("metal", "#0d1020", [0, 1.7, -0.34], [3.0, 1.2, 0.04]);
  p.box("screen", "#ffffff", [0, 1.7, -0.31], [2.9, 1.1, 0.005], 0, [0, 0, 0], 1.1);
  p.box("glow", accent, [0, 2.55, -0.34], [3.0, 0.05, 0.02], 0, [0, 0, 0], 1.5);
}

/** Window bench, 2.6 x 0.64 m: an oak frame on steel feet and a long cushion with two throw pillows, facing +z. */
export function bench(p: Piece, seed = 0): void {
  const c = SEATS[seed % SEATS.length];
  p.box("wood", OAK, [0, 0.3, 0], [2.6, 0.08, 0.62], 0.01);
  for (const sx of [-1, 1]) p.box("metal", BLACK, [sx * 1.2, 0.13, 0], [0.05, 0.26, 0.5]);
  p.box("fabric", c, [0, 0.4, 0.02], [2.5, 0.12, 0.56], 0.03);
  p.box("fabric", c, [0, 0.62, -0.24], [2.5, 0.36, 0.1], 0.03, [-0.12, 0, 0]);
  for (const x of [-0.8, 0.9]) p.box("fabric", SEATS[(seed + 2) % SEATS.length], [x, 0.58, -0.08], [0.36, 0.3, 0.1], 0.03, [-0.35, x * 0.12, 0]);
}
/** `#rrggbb` lightened towards white by `k` (0..1): the rug's border. */
function lighter(hex: string, k: number): string {
  const n = parseInt(hex.slice(1), 16);
  const ch = (shift: number) => Math.round(((n >> shift) & 255) + (255 - ((n >> shift) & 255)) * k);
  return `#${[16, 8, 0].map((s) => ch(s).toString(16).padStart(2, "0")).join("")}`;
}

/**
 * The rug of a zone: a felt pad (a polished stone inlay for the lobby) with a lighter border, a hand's width in from its edge.
 * Low (look-2): its top stays under the band where the floor's overlays lie (light pools, blob shadows and rings, 16 mm
 * and up), at least 6 mm under it, and 6 mm over the stone (2 mm), so nothing on it ties its depth.
 */
export const ZONE_RUG_TOP = 0.008;
export const ZONE_RUG_EDGE_TOP = 0.01;
export function zoneRug(b: Batch, z: Zone): void {
  const p = pieceAt(b, z.x, z.z);
  const color = ZONE_RUG[z.kind];
  const finish = z.kind === "lobby" ? "stone" : "felt";
  const w = z.w - 0.3;
  const d = z.d - 0.3;
  p.box(finish, color, [0, ZONE_RUG_TOP / 2, 0], [w, ZONE_RUG_TOP, d]);
  const edge = lighter(color, 0.35);
  for (const sz of [-1, 1]) p.box(finish, edge, [0, ZONE_RUG_EDGE_TOP / 2, sz * (d / 2 - 0.06)], [w, ZONE_RUG_EDGE_TOP, 0.12]);
  for (const sx of [-1, 1]) p.box(finish, edge, [sx * (w / 2 - 0.06), ZONE_RUG_EDGE_TOP / 2, 0], [0.12, ZONE_RUG_EDGE_TOP, d - 0.24]);
}
