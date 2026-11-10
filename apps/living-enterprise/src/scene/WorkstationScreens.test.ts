import { describe, expect, it } from "vitest";
import { BREATH_MIN_S } from "./life/calmLight";
import * as THREE from "three";
import { WORKER_STATES } from "@/domain/types";
import { FAILED_BREATH_S, LINE_MIN_PX, POOL, POOL_HEX, easeColor, failedIntensity, lineDetail, screenTint } from "./WorkstationScreens";

describe("a failed desk's screen", () => {
  const samples = (reduced: boolean) => Array.from({ length: 60 * 12 }, (_, i) => failedIntensity(i / 60, reduced));

  it("breathes slowly instead of flickering: one smooth rise per breath, no step in a frame", () => {
    // Regression (crisp slice): it flickered with sin(23 t) > 0.6, ~3.7 on/off a second, over WCAG 2.3.1's three.
    expect(FAILED_BREATH_S).toBeGreaterThanOrEqual(BREATH_MIN_S);
    const s = samples(false);
    let rises = 0;
    let maxStep = 0;
    for (let i = 1; i < s.length - 1; i++) {
      maxStep = Math.max(maxStep, Math.abs(s[i] - s[i - 1]));
      if (s[i] > s[i - 1] && s[i] >= s[i + 1]) rises++;
    }
    expect(rises / 12).toBeLessThanOrEqual(1 / BREATH_MIN_S);
    expect(maxStep / Math.max(...s)).toBeLessThan(0.01);
    expect(Math.min(...s)).toBeGreaterThan(0.7 * Math.max(...s));
  });

  it("holds still with reduced motion", () => {
    expect(new Set(samples(true)).size).toBe(1);
  });
});

describe("the scrolling activity lines' level of detail", () => {
  it("draws nothing thinner than LINE_MIN_PX (a moving sub-pixel line crawls), all of it from a little more, and fades between", () => {
    expect(lineDetail(0.8)).toBe(0);
    expect(lineDetail(LINE_MIN_PX)).toBe(0);
    expect(lineDetail(2.25)).toBeCloseTo(0.5, 9);
    expect(lineDetail(3)).toBe(1);
    expect(lineDetail(40)).toBe(1);
  });
});

// final-look review (2026-11-09): the cyan monitor glow blew out and an error desk's red pool read as a stain on the rug.
describe("a desk's light stays calm", () => {
  const lum = (c: THREE.Color) => 0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b;
  it("keeps every screen under the bloom threshold at its brightest, the failed breath included", () => {
    for (const st of WORKER_STATES) {
      const t = screenTint(st);
      const peak = st === "FAILED" ? Math.max(...Array.from({ length: 300 }, (_, i) => failedIntensity(i / 50, false))) : t.intensity;
      expect(lum(new THREE.Color(t.color).multiplyScalar(peak)), st).toBeLessThan(1.2 * 0.8);
    }
  });

  it("lights its pool in one warm white whatever the state, never the error red, and no stronger for a failure", () => {
    const hsl = { h: 0, s: 0, l: 0 };
    new THREE.Color(POOL_HEX).getHSL(hsl, THREE.SRGBColorSpace);
    expect(hsl.s).toBeLessThan(0.6);
    expect(hsl.l).toBeGreaterThan(0.85);
    expect(POOL.FAILED).toBeLessThanOrEqual(POOL.WORKING);
    expect(Math.max(...Object.values(POOL))).toBeLessThanOrEqual(0.2);
  });
});

describe("an eased screen or pool colour (P2: no GPU upload once settled)", () => {
  it("changes while it travels, arrives exactly, then reports no change, so the instance colours are not re-uploaded", () => {
    const drawn = new THREE.Color(0, 0, 0);
    const goal = new THREE.Color("#60a5fa");
    let frames = 0;
    while (easeColor(drawn, goal, 0.2)) if (++frames > 200) break;
    expect(frames).toBeGreaterThan(5);
    expect(frames).toBeLessThan(200);
    expect(drawn.equals(goal)).toBe(true);
    for (let i = 0; i < 10; i++) expect(easeColor(drawn, goal, 0.2)).toBe(false);
  });
});
