/**
 * Living greenery for the merged interior (building/batch.ts): foliage made of individual leaf cards
 * (a pointed leaf folded along its spine, eight triangles), seeded so every load grows the same plant.
 * A green wall is a timber frame packed with leaves on a dark felt backing, so it reads as foliage, not
 * a green slab; a planter is a concrete trough with a dense clump and a few taller stems. Pure.
 */
import * as THREE from "three";
import type { Piece } from "../batch";

/** One leaf, base at the origin, pointing along +z, 0.32 m long. */
export const LEAF = (() => {
  const pts = [0, 0, 0, 0.055, 0.012, 0.09, 0, -0.008, 0.11, -0.055, 0.012, 0.09, 0.05, 0.012, 0.19, 0, -0.008, 0.22, -0.05, 0.012, 0.19, 0, 0, 0.32];
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
  g.setIndex([0, 1, 2, 0, 2, 3, 1, 4, 2, 2, 4, 5, 2, 5, 6, 2, 6, 3, 4, 7, 5, 5, 7, 6]);
  g.computeVertexNormals();
  return g;
})();

const GREENS = ["#2b6a47", "#3f9262", "#25593c", "#4f9f6c", "#346f3a", "#5a9a54"];

/** A seeded random stream (Park–Miller), so the same plant grows on every load. */
export function seeded(seed: number): () => number {
  let s = Math.max(1, Math.floor(seed)) % 2147483647;
  return () => { s = (s * 16807) % 2147483647; return s / 2147483647; };
}

/** Leaves on a vertical panel `w` × `h` centred at `at`, facing +z, `depth` deep. */
export function leafPanel(p: Piece, at: readonly [number, number, number], w: number, h: number, depth: number, density: number, seed: number): void {
  const rnd = seeded(seed);
  const n = Math.round(w * h * density);
  for (let i = 0; i < n; i++) {
    const x = at[0] + (rnd() - 0.5) * w;
    const y = at[1] + (rnd() - 0.5) * h;
    const z = at[2] + rnd() * depth;
    // Turned left or right, then tipped up or down out of the wall: the leaf's face turns to the room.
    const s = 0.8 + rnd() * 0.7;
    const tip = (rnd() < 0.62 ? -1 : 1) * (0.7 + rnd() * 0.9);
    p.child([x, y, z], (rnd() - 0.5) * 1.8).part("foliage", GREENS[Math.floor(rnd() * GREENS.length)], LEAF, [0, 0, 0], [tip, 0, (rnd() - 0.5) * 0.5], [s, s, s]);
  }
}

/** A loose clump of leaves over an ellipse `rx` × `rz`, from `y0` to `y0 + h`, leaves pointing up and out. */
export function leafClump(p: Piece, at: readonly [number, number, number], rx: number, rz: number, h: number, count: number, seed: number): void {
  const rnd = seeded(seed);
  for (let i = 0; i < count; i++) {
    const a = rnd() * Math.PI * 2;
    const r = Math.sqrt(rnd());
    const y = at[1] + rnd() * h * (1 - r * 0.4);
    const s = 0.8 + rnd() * 0.8;
    // Facing outward from the clump's middle, tipped up from the horizontal.
    p.child([at[0] + Math.sin(a) * r * rx, y, at[2] + Math.cos(a) * r * rz], a + (rnd() - 0.5) * 0.8).part("foliage", GREENS[Math.floor(rnd() * GREENS.length)], LEAF, [0, 0, 0], [-0.25 - rnd() * 0.9, 0, (rnd() - 0.5) * 0.6], [s, s, s]);
  }
}

/** Green wall, 6.2 × 2.8 m, facing +z: oak frame, felt backing, leaves packed over its face. */
export function greenWall(p: Piece): void {
  p.box("wood", "#d8c3a5", [0, 1.45, -0.12], [6.3, 2.95, 0.1], 0.02);
  p.box("felt", "#1d2a22", [0, 1.45, -0.06], [6.05, 2.7, 0.04]);
  leafPanel(p, [0, 1.45, -0.05], 5.95, 2.6, 0.2, 105, 41);
  // A timber ledge with a low trough along the foot of the wall.
  p.box("concrete", "#9a958c", [0, 0.18, 0.05], [6.1, 0.36, 0.26], 0.03);
  leafClump(p, [0, 0.3, 0.05], 2.9, 0.12, 0.3, 140, 43);
}

/** Planter, 2.5 × 0.6 m: a bevelled concrete trough, soil, a dense clump and a few taller stems. */
export function planter(p: Piece, seed = 7): void {
  p.box("concrete", "#a7a198", [0, 0.27, 0], [2.5, 0.54, 0.6], 0.04);
  p.box("felt", "#2b2118", [0, 0.53, 0], [2.36, 0.02, 0.46]);
  leafClump(p, [0, 0.52, 0], 1.12, 0.22, 0.45, 220, seed);
  const rnd = seeded(seed + 101);
  for (let i = 0; i < 5; i++) {
    const x = -1 + i * 0.5 + (rnd() - 0.5) * 0.2;
    p.cyl("wood", "#4a3a28", [x, 0.85, (rnd() - 0.5) * 0.2], 0.008, 0.012, 0.65, 5);
    leafClump(p, [x, 1.05, 0], 0.22, 0.18, 0.35, 26, seed + i * 13);
  }
}
