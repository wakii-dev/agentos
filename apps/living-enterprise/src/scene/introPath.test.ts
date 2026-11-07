import * as THREE from "three";
import { describe, expect, it } from "vitest";
import { FLOOR_HEIGHT } from "@/engine/levels";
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
