/**
 * The furniture of the plan's fixtures (building/plan.ts FIXTURES), built as shaped procedural pieces in
 * each fixture's local space (x across, y up, z forward = the way it faces), inside its footprint
 * (plan.ts FOOTPRINT): bevelled cushions on a plinth and slim metal legs, timber with grain, brushed
 * metal, stone tops, felt booths, glass with a frame. Every part lands in a merged finish of the floor
 * (building/batch.ts), so the detail costs triangles, not draw calls. Pure.
 */
import type { FixtureKind } from "../plan";
import type { Piece } from "../batch";
import { ROOM_GLASS } from "./glass";
import { greenWall, planter, seeded } from "./greenery";

export const FABRIC = { warm: "#6b6157", oat: "#a39582", rust: "#9a5a43", teal: "#2f5157", charcoal: "#3c3a38", sage: "#7d8a72" } as const;
const BLACK = "#25272c";
const BRASS = "#b08d57";
const STEEL = "#9aa0aa";
const OAK = "#e6d3b5";
const WALNUT = "#ffffff";
const STONE = "#e4dfd6";

/** Four slim tapered legs under a body `w` × `d`, `h` tall. */
function legs(p: Piece, w: number, d: number, h: number, finish: "metal" | "wood" = "metal", color = BLACK): void {
  for (const sx of [-1, 1]) for (const sz of [-1, 1]) p.cyl(finish, color, [sx * (w / 2 - 0.08), h / 2, sz * (d / 2 - 0.08)], 0.018, 0.012, h, 8);
}

/** Three-seat sofa, 2.5 × 1.0 m: plinth on legs, three seat and back cushions, rolled arms, two throw pillows. */
export function sofa(p: Piece, color: string = FABRIC.warm, accent: string = FABRIC.rust): void {
  legs(p, 2.36, 0.86, 0.12);
  p.box("fabric", color, [0, 0.21, 0.02], [2.4, 0.18, 0.92], 0.04);
  for (const x of [-0.77, 0, 0.77]) {
    p.box("fabric", color, [x, 0.38, 0.08], [0.76, 0.16, 0.72], 0.06);
    p.box("fabric", color, [x, 0.64, -0.27], [0.74, 0.4, 0.2], 0.08, [-0.14, 0, 0]);
  }
  p.box("fabric", color, [0, 0.52, -0.38], [2.4, 0.46, 0.14], 0.05);
  for (const sx of [-1, 1]) p.box("fabric", color, [sx * 1.13, 0.4, 0.02], [0.16, 0.48, 0.92], 0.07);
  for (const sx of [-1, 1]) p.box("fabric", accent, [sx * 0.82, 0.62, -0.13], [0.4, 0.36, 0.12], 0.06, [-0.25, sx * 0.25, sx * 0.08]);
}

/** Lounge armchair, 0.84 m square: oak legs, a deep cushion, a curved back and arms. */
export function armchair(p: Piece, color: string = FABRIC.oat): void {
  legs(p, 0.7, 0.66, 0.16, "wood", OAK);
  p.box("fabric", color, [0, 0.24, 0.03], [0.76, 0.16, 0.72], 0.05);
  p.box("fabric", color, [0, 0.38, 0.06], [0.58, 0.14, 0.6], 0.06);
  p.box("fabric", color, [0, 0.6, -0.29], [0.76, 0.5, 0.14], 0.06, [-0.12, 0, 0]);
  for (const sx of [-1, 1]) p.box("fabric", color, [sx * 0.33, 0.44, 0.03], [0.1, 0.32, 0.68], 0.04);
}

/** Round coffee table, 1.1 m: walnut top on a brass pedestal, a stone tray, a book stack and a vase. */
export function coffeeTable(p: Piece): void {
  p.cyl("wood", WALNUT, [0, 0.4, 0], 0.52, 0.52, 0.045, 28);
  p.cyl("metal", BRASS, [0, 0.2, 0], 0.05, 0.07, 0.36, 12);
  p.cyl("metal", BRASS, [0, 0.015, 0], 0.32, 0.34, 0.03, 24);
  p.box("stone", STONE, [-0.15, 0.435, 0.05], [0.36, 0.02, 0.24], 0.008);
  p.box("leather", "#2f3a4a", [0.18, 0.44, -0.12], [0.26, 0.035, 0.2], 0.005);
  p.box("leather", "#a9603c", [0.19, 0.47, -0.11], [0.22, 0.03, 0.17], 0.005, [0, 0.3, 0]);
  p.cyl("stone", "#3a4a44", [-0.2, 0.5, 0.06], 0.035, 0.05, 0.14, 12);
}

/** Standing table, 0.9 m: stone disc on a black column and a heavy foot. */
export function standTable(p: Piece): void {
  p.cyl("stone", STONE, [0, 1.05, 0], 0.45, 0.45, 0.035, 28);
  p.cyl("metal", BLACK, [0, 0.53, 0], 0.035, 0.035, 1.02, 10);
  p.cyl("metal", BLACK, [0, 0.02, 0], 0.26, 0.28, 0.04, 20);
}

/** Phone booth, 1.3 m square: felt shell, glass door in a black frame, oak shelf, stool and a lit ceiling. */
export function booth(p: Piece, color: string = FABRIC.teal): void {
  p.box("felt", color, [0, 1.15, -0.6], [1.3, 2.3, 0.08], 0.02);
  for (const sx of [-1, 1]) p.box("felt", color, [sx * 0.61, 1.15, 0], [0.08, 2.3, 1.28], 0.02);
  p.box("felt", color, [0, 2.32, 0], [1.3, 0.08, 1.3], 0.02);
  p.box("wood", OAK, [0, 0.02, 0], [1.2, 0.04, 1.2]);
  p.box("glass", ROOM_GLASS, [0, 1.12, 0.6], [1.14, 2.14, 0.02]);
  for (const sx of [-1, 1]) p.box("metal", BLACK, [sx * 0.57, 1.12, 0.6], [0.04, 2.2, 0.05]);
  p.box("metal", BLACK, [0.46, 1.05, 0.64], [0.02, 0.5, 0.03], 0.008);
  p.box("wood", OAK, [0, 1.02, -0.4], [1.0, 0.04, 0.34], 0.01);
  p.cyl("leather", "#5a3a28", [0, 0.6, 0.05], 0.2, 0.2, 0.08, 18);
  p.cyl("metal", STEEL, [0, 0.3, 0.05], 0.025, 0.025, 0.56, 8);
  p.box("glow", "#fff0dc", [0, 2.27, 0], [0.9, 0.015, 0.9], 0, [0, 0, 0], 1.1);
}

/** Meeting pod, 3.4 × 2.8 m: steel-framed glass box, felt roof with timber slats, table for four, pendant, screen. */
export function meetingPod(p: Piece): void {
  const W = 3.4, D = 2.8, Hh = 2.45;
  for (const sx of [-1, 1]) for (const sz of [-1, 1]) p.box("metal", BLACK, [sx * (W / 2 - 0.03), Hh / 2, sz * (D / 2 - 0.03)], [0.06, Hh, 0.06]);
  p.box("glass", ROOM_GLASS, [0, 1.2, -D / 2 + 0.02], [W - 0.1, 2.36, 0.02]);
  p.box("glass", ROOM_GLASS, [-0.45, 1.2, D / 2 - 0.02], [W - 1.0, 2.36, 0.02]);
  p.box("glass", ROOM_GLASS, [W / 2 - 0.47, 1.2, D / 2 - 0.08], [0.84, 2.36, 0.02]);
  for (const sx of [-1, 1]) p.box("glass", ROOM_GLASS, [sx * (W / 2 - 0.02), 1.2, 0], [0.02, 2.36, D - 0.1]);
  p.box("felt", FABRIC.charcoal, [0, Hh, 0], [W, 0.1, D], 0.02);
  for (let x = -W / 2 + 0.2; x < W / 2; x += 0.24) p.box("wood", OAK, [x, Hh - 0.08, 0], [0.05, 0.06, D - 0.2]);
  p.box("wood", WALNUT, [0, 0.74, 0], [2.0, 0.05, 0.95], 0.02);
  for (const sx of [-1, 1]) p.box("metal", BLACK, [sx * 0.78, 0.36, 0], [0.05, 0.72, 0.7]);
  for (const sx of [-1, 1]) for (const sz of [-1, 1]) chair(p.child([sx * 0.55, 0, sz * 0.85], sz > 0 ? Math.PI : 0), FABRIC.oat);
  p.cyl("metal", BLACK, [0, 2.1, 0], 0.006, 0.006, 0.6, 6);
  p.box("glow", "#fff1dc", [0, 1.8, 0], [1.6, 0.03, 0.08], 0.01, [0, 0, 0], 1.6);
  p.box("metal", BLACK, [0, 1.45, -D / 2 + 0.08], [1.5, 0.88, 0.04]);
  p.box("screen", "#ffffff", [0, 1.45, -D / 2 + 0.105], [1.42, 0.8, 0.005], 0, [0, 0, 0], 1.1);
  p.box("fabric", FABRIC.charcoal, [0, 0.012, 0], [W - 0.3, 0.015, D - 0.3]);
}

/** A meeting chair facing +z: upholstered shell on a four-star base. */
export function chair(p: Piece, color: string): void {
  p.box("fabric", color, [0, 0.46, 0.02], [0.5, 0.09, 0.48], 0.035);
  p.box("fabric", color, [0, 0.78, -0.22], [0.48, 0.5, 0.07], 0.03, [-0.1, 0, 0]);
  p.cyl("metal", STEEL, [0, 0.24, 0.02], 0.022, 0.022, 0.4, 8);
  for (let i = 0; i < 4; i++) p.box("metal", STEEL, [0, 0.035, 0.02], [0.56, 0.025, 0.04], 0.008, [0, i * Math.PI / 4, 0]);
}

/** Bookshelf, 2.5 × 0.44 × 2.0 m: oak carcass, five shelves of books of many sizes, a few objects. */
export function bookshelf(p: Piece, seed = 3): void {
  for (const sx of [-1, 1]) p.box("wood", OAK, [sx * 1.23, 1.0, 0], [0.04, 2.0, 0.44]);
  p.box("wood", OAK, [0, 0.03, 0], [2.5, 0.06, 0.44]);
  p.box("wood", "#cdb796", [0, 1.0, -0.2], [2.44, 2.0, 0.02]);
  const rnd = seeded(seed);
  const spines = ["#7a2f2a", "#2f3a4a", "#c9b38a", "#3f5a46", "#d6d0c4", "#8a5a2c", "#1f2430", "#a9603c"];
  for (let s = 0; s < 5; s++) {
    const y = 0.08 + s * 0.39;
    p.box("wood", OAK, [0, y + 0.37, 0], [2.42, 0.03, 0.42]);
    let x = -1.18;
    while (x < 1.12) {
      if (rnd() < 0.1) { p.cyl("stone", rnd() < 0.5 ? "#3a4a44" : "#d9d2c5", [x + 0.08, y + 0.1, 0.02], 0.05, 0.07, 0.2, 10); x += 0.22; continue; }
      const t = 0.025 + rnd() * 0.04;
      const h = 0.2 + rnd() * 0.12;
      p.box("leather", spines[Math.floor(rnd() * spines.length)], [x + t / 2, y + h / 2, 0.02], [t, h, 0.24 + rnd() * 0.06], 0, [0, 0, rnd() < 0.08 ? 0.2 : 0]);
      x += t + 0.004;
    }
  }
}

/** Pantry, 4.3 × 2.5 m: oak island with a stone top and a brass foot rail, back counter, cabinets, coffee machine, pendants, stools. */
export function pantry(p: Piece): void {
  p.box("wood", OAK, [0, 0.46, 0.5], [3.2, 0.92, 0.9], 0.02);
  p.box("stone", STONE, [0, 0.945, 0.5], [3.3, 0.05, 1.05], 0.015);
  p.cyl("metal", BRASS, [0, 0.2, 1.0], 0.015, 0.015, 3.1, 8, [0, 0, Math.PI / 2]);
  p.box("wood", "#cdb796", [0, 0.46, -0.9], [4.3, 0.92, 0.62], 0.02);
  p.box("stone", STONE, [0, 0.945, -0.9], [4.3, 0.05, 0.68], 0.015);
  p.box("stone", "#cfc8bc", [0, 1.3, -1.19], [4.3, 0.66, 0.03]);
  p.box("wood", OAK, [0, 2.0, -1.03], [4.3, 0.74, 0.36], 0.02);
  for (let x = -1.8; x <= 1.81; x += 0.72) p.box("metal", BRASS, [x + 0.3, 1.72, -0.84], [0.12, 0.012, 0.012]);
  p.box("metal", "#2b2e35", [-1.4, 1.17, -0.95], [0.36, 0.4, 0.36], 0.03);
  p.box("glow", "#ffcf8a", [-1.4, 1.22, -0.765], [0.08, 0.03, 0.005], 0, [0, 0, 0], 1.4);
  p.box("metal", STEEL, [0.9, 0.975, -0.95], [0.5, 0.02, 0.36]);
  for (const x of [-1.0, 0, 1.0]) {
    p.cyl("metal", BLACK, [x, 2.95, 0.5], 0.004, 0.004, 0.6, 5);
    p.cyl("glow", "#ffe6c0", [x, 2.62, 0.5], 0.07, 0.14, 0.12, 14, [0, 0, 0], 1.5);
  }
  for (const x of [-1.1, -0.37, 0.37, 1.1]) {
    p.cyl("leather", "#5a3a28", [x, 0.7, 1.06], 0.17, 0.17, 0.06, 16);
    p.cyl("metal", BLACK, [x, 0.35, 1.06], 0.02, 0.02, 0.68, 8);
    p.cyl("metal", BLACK, [x, 0.25, 1.06], 0.13, 0.13, 0.015, 14);
  }
}

/** Media wall, 5.2 × 0.28 m: a dark frame, the live dashboard, an oak surround. */
export function mediaWall(p: Piece): void {
  p.box("wood", OAK, [0, 1.5, -0.08], [5.3, 2.9, 0.1], 0.02);
  p.box("metal", "#15181f", [0, 1.55, 0.0], [4.95, 2.35, 0.06], 0.01);
  p.box("screen", "#ffffff", [0, 1.55, 0.035], [4.8, 2.2, 0.005], 0, [0, 0, 0], 1.15);
  p.box("wood", WALNUT, [0, 0.2, 0.0], [4.0, 0.4, 0.26], 0.02);
}

/** Partition, 2.4 m: vertical oak slats on a black base and a top rail. */
export function partition(p: Piece): void {
  p.box("metal", BLACK, [0, 0.03, 0], [2.4, 0.06, 0.1]);
  p.box("wood", OAK, [0, 1.58, 0], [2.4, 0.04, 0.08]);
  for (let x = -1.16; x <= 1.161; x += 0.08) p.box("wood", OAK, [x, 0.82, 0], [0.04, 1.5, 0.06]);
}

/** The pieces of each fixture kind. */
export const BUILD: Readonly<Record<Exclude<FixtureKind, "glassRoom" | "collabTable" | "whiteboard" | "storage" | "display" | "counter" | "bench">, (p: Piece, seed: number) => void>> = {
  sofa: (p, s) => sofa(p, [FABRIC.warm, FABRIC.teal, FABRIC.charcoal][s % 3], [FABRIC.rust, FABRIC.oat, FABRIC.sage][s % 3]),
  armchair: (p, s) => armchair(p, [FABRIC.oat, FABRIC.rust, FABRIC.sage][s % 3]),
  coffeeTable: (p) => coffeeTable(p),
  booth: (p, s) => booth(p, [FABRIC.teal, FABRIC.sage, FABRIC.rust][s % 3]),
  meetingPod: (p) => meetingPod(p),
  bookshelf: (p, s) => bookshelf(p, s + 3),
  pantry: (p) => pantry(p),
  mediaWall: (p) => mediaWall(p),
  greenWall: (p) => greenWall(p),
  planter: (p, s) => planter(p, s + 7),
  partition: (p) => partition(p),
  standTable: (p) => standTable(p),
};
