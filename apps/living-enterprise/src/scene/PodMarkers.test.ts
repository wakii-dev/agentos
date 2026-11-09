/**
 * look-2, the "over-saturated mats": the pods' rims are a calmed team colour at a low gain on a lighter rug, and the desks'
 * light pools lie clear of the rug's height (a depth tie the covering's offset alone resolved).
 */
import * as THREE from "three";
import { describe, expect, it } from "vitest";
import { DEPARTMENTS } from "@/demo/departments";
import { RIM_GAIN, RIM_SATURATION, rimColor, RUG_BASE, RUG_TEAM_TINT, RUG_Y } from "./PodMarkers";
import { DESK_POOL_Y } from "./WorkstationScreens";

const hsl = (hex: string) => { const o = { h: 0, s: 0, l: 0 }; new THREE.Color(hex).getHSL(o, THREE.SRGBColorSpace); return o; };

describe("pod rugs and rims", () => {
  it("light a rim at under unit gain, in its team's hue and lightness with the saturation cut", () => {
    expect(RIM_GAIN).toBeLessThanOrEqual(1);
    for (const d of DEPARTMENTS) {
      const a = hsl(d.color);
      const b = hsl(rimColor(d.color));
      // Within 8-bit rounding of the hex.
      expect(Math.abs(b.s - a.s * RIM_SATURATION), d.id).toBeLessThan(0.015);
      expect(Math.abs(b.l - a.l), d.id).toBeLessThan(0.01);
      if (a.s > 0.05) expect(Math.abs(b.h - a.h), d.id).toBeLessThan(0.01);
    }
  });

  it("lay the rug in a neutral mid grey, lighter than the charcoal it was, its team's colour a hint only", () => {
    const { l, s } = hsl(RUG_BASE);
    expect(l).toBeGreaterThan(hsl("#34302c").l + 0.05);
    expect(s).toBeLessThan(0.1);
    // Not warm: blue at least red (the dusk light warms the floor; a warm base read rust in the overview).
    const c = new THREE.Color(RUG_BASE);
    expect(c.b).toBeGreaterThanOrEqual(c.r);
    expect(RUG_TEAM_TINT).toBeLessThanOrEqual(0.08);
  });

  it("lift the desks' light pools at least 2 mm off the rugs, under the rims", () => {
    expect(DESK_POOL_Y - RUG_Y).toBeGreaterThanOrEqual(0.002);
    expect(DESK_POOL_Y).toBeLessThan(0.03);
  });
});
