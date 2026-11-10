// @vitest-environment node
/**
 * The soft pool of light that replaced every ring at someone's feet (rings slice, owner 2026-11-08): who has one, its
 * shape (no edge, no line), and its light over time (a slow fade in, then steady, never a pulse).
 */
import { describe, expect, it } from "vitest";
import { MAX_POOLS, POOL_FADE_S, POOL_STRENGTH, poolGoals, poolLevel, poolMaterial, poolProfile, stepPools, type PoolEntry, type PoolRole } from "./softPool";

const NOBODY = { selectedWorkerId: null, hoveredWorkerId: null };
const FRAME = 1 / 60;

/** The light of `id`'s pool, frame by frame, for `seconds` under `goals`. */
function run(entries: PoolEntry[], goals: Map<string, PoolRole>, seconds: number, id: string): number[] {
  const out: number[] = [];
  for (let t = 0; t < seconds - 1e-9; t += FRAME) {
    stepPools(entries, goals, FRAME);
    const e = entries.find((x) => x.id === id);
    out.push(e ? poolLevel(e) : 0);
  }
  return out;
}

describe("who stands in a pool", () => {
  it("nobody by default; the followed person brightly; the hovered and the selected dimmer; follow wins", () => {
    expect(poolGoals(NOBODY, null).size).toBe(0);
    expect(poolGoals({ selectedWorkerId: "a", hoveredWorkerId: "b" }, "c")).toEqual(new Map([["a", "focus"], ["b", "focus"], ["c", "follow"]]));
    expect(poolGoals({ selectedWorkerId: "a", hoveredWorkerId: null }, "a").get("a")).toBe("follow");
    expect(POOL_STRENGTH.focus).toBeLessThan(POOL_STRENGTH.follow);
  });
});

describe("its shape", () => {
  it("fades to nothing with no edge: 1 at the centre, 0 at the rim with a flat slope, never rising outward", () => {
    expect(poolProfile(0)).toBe(1);
    expect(poolProfile(1)).toBe(0);
    expect(poolProfile(1.5)).toBe(0);
    const slope = (r: number) => (poolProfile(r + 1e-4) - poolProfile(r - 1e-4)) / 2e-4;
    expect(Math.abs(slope(0.9999))).toBeLessThan(1e-3);
    for (let r = 0; r < 1; r += 0.01) expect(poolProfile(r + 0.01)).toBeLessThanOrEqual(poolProfile(r));
  });

  it("is drawn by the same profile, additive and never writing depth (a floor light, not a disc)", () => {
    const m = poolMaterial();
    expect(m.fragmentShader).toMatch(/float light = q \* q;/);
    expect(m.depthWrite).toBe(false);
    expect(m.transparent).toBe(true);
  });
});

describe("its light over time", () => {
  it("fades in over POOL_FADE_S (about 0.6 s) with no step, then holds steady: no pulse", () => {
    const entries: PoolEntry[] = [];
    const lit = run(entries, new Map([["a", "follow"]]), 6, "a");
    const full = POOL_STRENGTH.follow;
    const at = (s: number) => lit[Math.round(s / FRAME) - 1];
    expect(POOL_FADE_S).toBeGreaterThanOrEqual(0.5);
    expect(POOL_FADE_S).toBeLessThanOrEqual(0.8);
    expect(at(POOL_FADE_S / 2)).toBeGreaterThan(full * 0.3);
    expect(at(POOL_FADE_S / 2)).toBeLessThan(full * 0.7);
    expect(at(POOL_FADE_S + FRAME)).toBeCloseTo(full, 6);
    for (let i = 1; i < lit.length; i++) expect(lit[i] - lit[i - 1], `frame ${i}`).toBeLessThan(full * 0.06);
    // Steady once in: every later frame the same light.
    expect(new Set(lit.slice(Math.ceil((POOL_FADE_S + 0.1) / FRAME)).map((v) => v.toFixed(9))).size).toBe(1);
  });

  it("dims, never jumps, from follow to focus, and fades out and is gone once nobody wants it", () => {
    const entries: PoolEntry[] = [];
    run(entries, new Map([["a", "follow"]]), 1, "a");
    const dim = run(entries, new Map([["a", "focus"]]), 4, "a");
    expect(dim[dim.length - 1]).toBeCloseTo(POOL_STRENGTH.focus, 3);
    for (let i = 1; i < dim.length; i++) expect(Math.abs(dim[i] - dim[i - 1])).toBeLessThan(POOL_STRENGTH.follow * 0.06);
    const out = run(entries, new Map(), 1, "a");
    for (let i = 1; i < out.length; i++) expect(out[i]).toBeLessThanOrEqual(out[i - 1]);
    expect(out[out.length - 1]).toBe(0);
    expect(entries).toEqual([]);
  });

  it("draws at most MAX_POOLS, the wanted ones first", () => {
    const entries: PoolEntry[] = [];
    for (let i = 0; i < 8; i++) stepPools(entries, new Map([[`p${i}`, "focus"]]), FRAME);
    expect(entries.length).toBeLessThanOrEqual(MAX_POOLS);
    expect(entries[0]).toMatchObject({ id: "p7", role: "focus" });
  });
});
