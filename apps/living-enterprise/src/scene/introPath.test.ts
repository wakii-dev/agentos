import * as THREE from "three";
import { describe, expect, it } from "vitest";
import { BUILDING_HEIGHT, FLOOR_COUNT, FLOOR_HEIGHT, SLAB_T, floorY } from "@/engine/levels";
import { ATRIUM, FLIGHTS, FLIGHT_W, HALF_D, HALF_W, LIFT } from "./building/plan";
import { ENTRY_CLEAR, INTRO_DURATION, INTRO_KEYS, pchip, samplePath } from "./introPath";
import { TOWER_D, TOWER_W } from "./WorldBackdrop";

const FPS = 60;

function sampleAll() {
  const p = new THREE.Vector3();
  const q = new THREE.Vector3();
  const out: { t: number; pos: THREE.Vector3; tgt: THREE.Vector3 }[] = [];
  for (let i = 0; i <= INTRO_DURATION * FPS; i++) {
    samplePath(i / FPS, p, q);
    out.push({ t: i / FPS, pos: p.clone(), tgt: q.clone() });
  }
  return out;
}

describe("intro camera path", () => {
  const s = sampleAll();

  it("passes every keyframe at its time", () => {
    const p = new THREE.Vector3();
    const q = new THREE.Vector3();
    for (const k of INTRO_KEYS) {
      samplePath(k.t, p, q);
      // Tolerance = the arc-length table's resolution (4000 steps over the whole path).
      expect(p.distanceTo(new THREE.Vector3(...k.pos))).toBeLessThan(0.6);
      expect(q.distanceTo(new THREE.Vector3(...k.tgt))).toBeLessThan(1.2);
    }
  });

  it("starts and settles at rest, so the orbit rig takes over without a jolt", () => {
    const step = (a: number) => s[a + 1].pos.distanceTo(s[a].pos);
    const peak = Math.max(...s.slice(0, -1).map((_, i) => step(i)));
    expect(step(0)).toBeLessThan(peak * 0.02);
    expect(step(s.length - 2)).toBeLessThan(peak * 0.02);
  });

  it("never jumps in speed from one frame to the next (C1 by arc length)", () => {
    // Largest frame-to-frame change in speed, as a share of the peak speed. The previous path (equal
    // parameter spans per key, eased only at the ends) measured 0.33 here: a visible lurch at a key.
    const speeds = s.slice(1).map((x, i) => x.pos.distanceTo(s[i].pos));
    const peak = Math.max(...speeds);
    let worst = 0;
    for (let i = 1; i < speeds.length; i++) worst = Math.max(worst, Math.abs(speeds[i] - speeds[i - 1]) / peak);
    expect(worst).toBeLessThan(0.03);
  });

  it("never cuts through a drawn slab, the stair or the lift (rises inside the atrium)", () => {
    // Clearance for the camera's near plane (0.25 m) plus a little.
    const M = 0.4;
    const inRect = (r: { minX: number; maxX: number; minZ: number; maxZ: number }, x: number, z: number, pad: number) =>
      x > r.minX - pad && x < r.maxX + pad && z > r.minZ - pad && z < r.maxZ + pad;
    const plate = { minX: -HALF_W, maxX: HALF_W, minZ: -HALF_D, maxZ: HALF_D };
    const hits: string[] = [];
    for (const { t, pos } of s) {
      const { x, y, z } = pos;
      for (let f = 1; f <= FLOOR_COUNT; f++) {
        const top = floorY(f);
        // Floors 1..n-1 are open over the atrium; the roof is not.
        const open = f < FLOOR_COUNT && inRect(ATRIUM, x, z, -M);
        if (y > top - SLAB_T - M && y < top + M && inRect(plate, x, z, M) && !open) hits.push(`slab ${f} at ${t.toFixed(2)} s`);
      }
      for (const fl of FLIGHTS) {
        const r = { minX: fl.x - FLIGHT_W / 2, maxX: fl.x + FLIGHT_W / 2, minZ: Math.min(fl.zBottom, fl.zTop), maxZ: Math.max(fl.zBottom, fl.zTop) };
        if (inRect(r, x, z, M) && y > floorY(fl.from) && y < floorY(fl.from) + FLOOR_HEIGHT + 1.2) hits.push(`stair ${fl.from} at ${t.toFixed(2)} s`);
      }
      if (inRect(LIFT, x, z, M) && y > -0.5 && y < BUILDING_HEIGHT) hits.push(`lift at ${t.toFixed(2)} s`);
    }
    expect([...new Set(hits.map((h) => h.replace(/ at .*/, "")))]).toEqual([]);
  });

  it("flies into the ground floor through the entrance gap, under floor 1", () => {
    // The first frame inside the footprint: below floor 1's slab and in the gap left free of fins.
    const inside = s.find((x) => Math.abs(x.pos.z) < TOWER_D / 2 + 0.6 && Math.abs(x.pos.x) < TOWER_W / 2);
    expect(inside).toBeDefined();
    expect(inside!.pos.y).toBeLessThan(FLOOR_HEIGHT - 0.5);
    expect(inside!.pos.y).toBeGreaterThan(0.8);
    expect(Math.abs(inside!.pos.x)).toBeLessThan(ENTRY_CLEAR - 0.6);
  });
});

describe("pchip", () => {
  it("is monotone between monotone points and hits them", () => {
    const f = pchip([0, 1, 3, 4], [0, 0.1, 0.9, 1]);
    let last = -1;
    for (let x = 0; x <= 4; x += 0.01) { const y = f(x); expect(y).toBeGreaterThanOrEqual(last - 1e-12); last = y; }
    expect(f(1)).toBeCloseTo(0.1, 10);
    expect(f(3)).toBeCloseTo(0.9, 10);
  });
});
