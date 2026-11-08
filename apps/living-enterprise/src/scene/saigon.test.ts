import { describe, expect, it } from "vitest";
import { cityBlocks, riverDistance, RIVER_HALF_WIDTH, type CityBlock, type Ring } from "./saigon";

const GROUND = -62;
const RING: Ring = { count: 400, rMin: 300, rMax: 640, hMin: 14, hMax: 56, wMin: 16, wMax: 34, seed: 77 };

/** The block's footprint corners, turned as the block is. */
function corners(b: CityBlock): [number, number][] {
  const c = Math.cos(b.rot);
  const s = Math.sin(b.rot);
  return [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([u, v]) => {
    const lx = (u * b.w) / 2;
    const lz = (v * b.d) / 2;
    return [b.x + lx * c + lz * s, b.z - lx * s + lz * c];
  });
}

/** Is world point (x, z) inside block `b`'s footprint? */
function inside(b: CityBlock, x: number, z: number): boolean {
  const c = Math.cos(b.rot);
  const s = Math.sin(b.rot);
  const dx = x - b.x;
  const dz = z - b.z;
  const lx = dx * c - dz * s;
  const lz = dx * s + dz * c;
  return Math.abs(lx) <= b.w / 2 + 1e-6 && Math.abs(lz) <= b.d / 2 + 1e-6;
}

describe("the skyline's blocks", () => {
  const blocks = cityBlocks(RING, GROUND);

  it("is the same city on every load", () => {
    expect(cityBlocks(RING, GROUND)).toEqual(blocks);
  });

  it("has steps and a broken roofline: setback towers on many blocks, plant rooms on most roofs", () => {
    const base = blocks.filter((b) => b.kind === 0).length;
    const setbacks = blocks.filter((b) => b.kind === 1).length;
    const plants = blocks.filter((b) => b.kind === 2).length;
    expect(base).toBeGreaterThan(RING.count * 0.95);
    expect(setbacks / base).toBeGreaterThan(0.35);
    expect(plants / base).toBeGreaterThan(0.45);
    // Facades differ: both glass and punched concrete, with a spread of busy and quiet buildings.
    const styles = blocks.filter((b) => b.kind === 0).map((b) => b.style);
    expect(styles.some((s) => s < 0.3) && styles.some((s) => s > 0.6)).toBe(true);
    const lit = blocks.filter((b) => b.kind === 0).map((b) => b.lit);
    expect(Math.max(...lit) - Math.min(...lit)).toBeGreaterThan(0.8);
    // Still cheap: one instanced draw per ring, a little over twice the boxes.
    expect(blocks.length).toBeLessThan(RING.count * 2.3);
  });

  it("stacks every setback and plant room on the roof below it, inside its footprint", () => {
    let below: CityBlock | null = null;
    for (const b of blocks) {
      if (b.kind === 0) { below = b; expect(b.y - b.h / 2).toBeCloseTo(GROUND, 6); continue; }
      expect(below).not.toBeNull();
      expect(b.y - b.h / 2).toBeCloseTo(below!.y + below!.h / 2, 6);
      for (const [x, z] of corners(b)) expect(inside(below!, x, z)).toBe(true);
      below = b;
    }
  });

  it("builds nothing in the river (the far ring, which the river crosses)", () => {
    const far = cityBlocks({ count: 900, rMin: 640, rMax: 5200, hMin: 10, hMax: 58, wMin: 22, wMax: 54, seed: 123 }, GROUND);
    expect(far.length).toBeGreaterThan(900 * 0.95);
    for (const b of far) expect(riverDistance(b.x, b.z)).toBeGreaterThanOrEqual(RIVER_HALF_WIDTH + 45);
  });
});
