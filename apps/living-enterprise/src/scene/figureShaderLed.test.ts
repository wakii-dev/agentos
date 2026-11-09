// @vitest-environment node
/**
 * The three LED intensities (owner design sheet 2026-11-08): a soft steady glow at rest, a light running slowly along
 * the lines while processing, a slow pulse when someone must step in; never a blink (e2e/flicker.spec.ts: under three
 * flashes a second), never bright enough to bloom.
 */
import { describe, expect, it } from "vitest";
import { WORKER_STATES } from "@/domain/types";
import { LED_STATE_HEX } from "@/ui/labels";
import * as THREE from "three";
import { ARM_REST, cameraPixel, LED_MIN_NEAR_PX, LED_MIN_PX, ledMinPx, LED_PEAK, LED_SURROUND_DARK, LED_SURROUND_M, LED_SURROUND_PX, LED_FINE_CAP_M, LED_FINE_MIN_PX, ledFineHalfWidth, ledFar, ledHalfWidth, ledOf, ledPeakRadiance, ledRadiance, ledUniforms, PULSE_FLOOR, PULSE_S, pulseAt, RUN_S, runAt, setLed, tickLeds, LED_SHARED } from "./figureShaderLed";

/** Bloom starts at this luminance (Effects.tsx). */
const BLOOM_THRESHOLD = 1.2;

describe("what the LEDs show in each state", () => {
  it("is total over WorkerState, in the state's LED colour", () => {
    for (const st of WORKER_STATES) expect(ledOf(st).hex, st).toBe(LED_STATE_HEX[st].hex);
  });

  it("glows steady when ready or resting, runs while processing (arm lines at full), pulses when someone must step in", () => {
    expect(Object.fromEntries(WORKER_STATES.map((st) => [st, [ledOf(st).mode, ledOf(st).arms]]))).toEqual({
      IDLE: ["steady", ARM_REST], COMPLETED: ["steady", ARM_REST], OFFLINE: ["steady", ARM_REST],
      WORKING: ["running", 1], COLLABORATING: ["running", 1],
      WAITING_APPROVAL: ["pulse", ARM_REST], FAILED: ["pulse", ARM_REST],
    });
  });

  it("keeps the shoulder and arm lines softly lit when not processing (review 2026-11-08: unlit, they read as dark seams)", () => {
    expect(ARM_REST).toBeGreaterThanOrEqual(0.5);
    expect(ARM_REST).toBeLessThan(1);
    for (const st of WORKER_STATES) expect(ledOf(st).arms * ledOf(st).level, st).toBeGreaterThan(0.3);
  });

  it("rests dimmer than it works", () => {
    for (const st of WORKER_STATES.filter((x) => x !== "OFFLINE")) expect(ledOf("OFFLINE").level, st).toBeLessThan(ledOf(st).level * 0.7);
  });

  it("never reaches the bloom threshold, in any state at its brightest", () => {
    for (const st of WORKER_STATES) {
      const c = ledRadiance(ledOf(st).hex, LED_PEAK).multiplyScalar(ledOf(st).level);
      expect(Math.max(c.r, c.g, c.b), st).toBeLessThanOrEqual(1);
      expect(0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b, st).toBeLessThan(BLOOM_THRESHOLD * 0.8);
    }
  });
});

/** Opposite swings of at least `step` (a share of the level), per second, over `seconds` sampled at 120 Hz. */
function swingsPerSecond(f: (t: number) => number, step: number, seconds: number): number {
  let dir = 0;
  let lo = f(0);
  let hi = lo;
  let n = 0;
  for (let i = 1; i <= seconds * 120; i++) {
    const v = f(i / 120);
    if (dir !== 1 && v - lo >= step) { n++; dir = 1; hi = v; lo = v; } else if (dir !== -1 && hi - v >= step) { n++; dir = -1; lo = v; hi = v; }
    hi = Math.max(hi, v); lo = Math.min(lo, v);
  }
  return n / 2 / seconds;
}

describe("the pulse and the running light", () => {
  it("pulses once every 1 to 2 s, on a soft curve that never goes out: far under 3 flashes a second", () => {
    expect(PULSE_S).toBeGreaterThanOrEqual(1);
    expect(PULSE_S).toBeLessThanOrEqual(2);
    expect(pulseAt(0)).toBeCloseTo(PULSE_FLOOR, 6);
    expect(pulseAt(PULSE_S / 2)).toBeCloseTo(1, 6);
    expect(swingsPerSecond(pulseAt, 0.1, 20)).toBeLessThan(1);
    // Soft easing: no step bigger than a few percent between two frames at 60 Hz.
    let worst = 0;
    for (let i = 1; i < 600; i++) worst = Math.max(worst, Math.abs(pulseAt(i / 60) - pulseAt((i - 1) / 60)));
    expect(worst).toBeLessThan(0.05);
  });

  it("runs slowly: any point of a line brightens once per pass, and a pass takes more than two seconds", () => {
    expect(RUN_S).toBeGreaterThan(2);
    for (const s of [0, 0.2, 0.45]) expect(swingsPerSecond((t) => runAt(s, t), 0.1, 26), `at ${s} m`).toBeLessThanOrEqual(1 / RUN_S + 0.05);
  });
});

describe("far off (review 2026-11-08: at mid range only a sliver, at far unreadable)", () => {
  // final-fix review: at mid range the 5 px floor painted whole arms. Thin near by and at mid range, 5 px far off only.
  it("keeps a line thin near by and at mid range, and LED_MIN_PX wide only far off", () => {
    const mpp = (d: number) => (2 * Math.tan((24 * Math.PI) / 180) * d) / 900;
    const arm = 0.0032;
    // Close up (2 m) and at mid range (4.5 m): the arm line is its own 6.4 mm, or at most about 2 px.
    expect(ledHalfWidth(arm, mpp(2), 0.02)).toBe(arm);
    expect((2 * ledHalfWidth(arm, mpp(4.5), 0.02)) / mpp(4.5)).toBeLessThanOrEqual(2.2);
    // Far off (15 m): the full LED_MIN_PX.
    expect((2 * ledHalfWidth(arm, mpp(15), 0.05)) / mpp(15)).toBeCloseTo(LED_MIN_PX, 6);
    expect(LED_MIN_NEAR_PX).toBeLessThan(LED_MIN_PX / 2);
    for (let m = 0.0005; m < 0.02; m += 0.0005) expect(ledMinPx(m + 0.0005)).toBeGreaterThanOrEqual(ledMinPx(m) - 1e-12);
  });

  it("widens a line with distance in screen space: never under ledMinPx pixels until its part's cap, never past the cap", () => {
    const hw = 0.0032;
    const cap = 0.04;
    let last = 0;
    for (const mPerPx of [0.0005, 0.001, 0.002, 0.004, 0.008, 0.016, 0.03, 0.06]) {
      const w = ledHalfWidth(hw, mPerPx, cap);
      expect(w, `${mPerPx} m/px`).toBeGreaterThanOrEqual(last);
      expect(w, `${mPerPx} m/px`).toBeGreaterThanOrEqual(Math.min(hw, cap));
      expect(w, `${mPerPx} m/px`).toBeLessThanOrEqual(cap);
      if (mPerPx * ledMinPx(mPerPx) * 0.5 <= cap) expect(2 * w / mPerPx, `${mPerPx} m/px`).toBeGreaterThanOrEqual(ledMinPx(mPerPx) - 1e-9);
      last = w;
    }
    // Near by, its own width: the screen does not widen a line that is already several pixels wide.
    expect(ledHalfWidth(hw, 0.0005, cap)).toBe(hw);
  });

  it("ramps from near to far smoothly and in one direction", () => {
    expect(ledFar(0)).toBe(0);
    expect(ledFar(1)).toBe(1);
    let last = 0;
    for (let px = 0; px <= 0.02; px += 0.0005) { const f = ledFar(px); expect(f).toBeGreaterThanOrEqual(last); last = f; }
  });

  it("glows brighter far off, but no status at its brightest reaches the bloom threshold", () => {
    for (const st of WORKER_STATES) {
      const { hex, level } = ledOf(st);
      const near = ledRadiance(hex, LED_PEAK).multiplyScalar(level);
      const far = ledPeakRadiance(hex, level);
      const lum = (c: THREE.Color) => 0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b;
      expect(lum(far), st).toBeGreaterThan(lum(near));
      expect(lum(far), st).toBeLessThan(BLOOM_THRESHOLD * 0.8);
    }
  });
});

// final-look review (2026-11-09): at mid range the amber and the red read weak on the pale silver jacket, far off the blue
// washed out. A line is wider far off, keeps its own saturated colour (the whiter core and the spill give way), and runs in
// a dark channel wider than itself at every range.
describe("status at mid and far range", () => {
  it("draws a far line at least 5 CSS px wide, in a dark channel at least 1.5 px each side, darkened most of the way", () => {
    expect(LED_MIN_PX).toBeGreaterThanOrEqual(5);
    expect(LED_SURROUND_PX).toBeGreaterThanOrEqual(1.5);
    expect(LED_SURROUND_M).toBeGreaterThan(0);
    expect(LED_SURROUND_DARK).toBeGreaterThanOrEqual(0.8);
  });

  it("keeps every status colour saturated at its brightest far off (HSL saturation of the drawn light ≥ 0.85)", () => {
    for (const st of WORKER_STATES.filter((x) => x !== "OFFLINE")) {
      const c = ledPeakRadiance(ledOf(st).hex, ledOf(st).level).convertLinearToSRGB();
      const hsl = { h: 0, s: 0, l: 0 };
      c.getHSL(hsl, THREE.LinearSRGBColorSpace);
      expect(hsl.s, st).toBeGreaterThanOrEqual(0.85);
    }
  });

  it("pulses from more than half its level: the call to step in reads in the trough too", () => {
    expect(PULSE_FLOOR).toBeGreaterThan(0.5);
  });
});

// r3-2 review: at the default camera the lines painted whole arms. Tuned twice as one number; now two kinds of line.
describe("the arm lines are fine at every range", () => {
  const mpp = (d: number) => (2 * Math.tan((24 * Math.PI) / 180) * d) / 900;
  /** A sleeve's width (m): the mesh's arm, about 9 cm across at the upper arm. */
  const SLEEVE_M = 0.09;

  it("never takes more than about a fifth of the sleeve, at any distance", () => {
    for (let d = 1; d <= 60; d += 0.5) expect((2 * ledFineHalfWidth(0.0032, mpp(d))) / SLEEVE_M, `${d} m`).toBeLessThanOrEqual(0.18);
  });

  it("is no more than about 1.5 CSS px wide from the mid range out, its own width close up", () => {
    expect(ledFineHalfWidth(0.0032, mpp(2))).toBe(0.0032);
    for (const d of [4.5, 8, 12, 15, 20, 30]) expect((2 * ledFineHalfWidth(0.0032, mpp(d))) / mpp(d), `${d} m`).toBeLessThanOrEqual(1.5);
  });

  it("holds about a pixel until its cap, and widens in one direction only", () => {
    expect(LED_FINE_MIN_PX).toBeGreaterThanOrEqual(1);
    expect(LED_FINE_CAP_M).toBeLessThan(0.01);
    let last = 0;
    for (let m = 0.0005; m < 0.05; m += 0.0005) { const w = ledFineHalfWidth(0.0032, m); expect(w).toBeGreaterThanOrEqual(last); last = w; }
  });
});

describe("a figure's LED uniforms", () => {
  it("are dark for a person, and carry the mode, level and arms for a digital worker", () => {
    const u = ledUniforms();
    setLed(u, null, 0);
    expect(u.uLedColor.value.getHex()).toBe(0);
    setLed(u, ledOf("WORKING"), 1.5);
    expect(u.uLed.value.toArray()).toEqual([1, ledOf("WORKING").level, 1, 1.5]);
    setLed(u, ledOf("WAITING_APPROVAL"), 0);
    expect(u.uLed.value.x).toBe(2);
  });

  it("hold still with reduced motion: the shared clock stops and motion is off", () => {
    tickLeds({ seconds: 42, reducedMotion: true, icons: true, pxPerDepth: 0.001, pxFlat: 0 });
    expect([LED_SHARED.uLedClock.value, LED_SHARED.uLedMotion.value]).toEqual([0, 0]);
    tickLeds({ seconds: 42, reducedMotion: false, icons: false, pxPerDepth: 0.001, pxFlat: 0 });
    expect([LED_SHARED.uLedClock.value, LED_SHARED.uLedMotion.value, LED_SHARED.uKindIcon.value]).toEqual([42, 1, 0]);
  });

  it("size a line by the camera's pixel: metres per pixel grow with depth, as on screen", () => {
    const cam = new THREE.PerspectiveCamera(48, 1.6, 0.1, 100);
    const { pxPerDepth, pxFlat } = cameraPixel(cam, 900);
    expect(pxFlat).toBe(0);
    // 10 m away at 48° over 900 px: a pixel is about 9.9 mm.
    expect(pxPerDepth * 10).toBeCloseTo((2 * Math.tan(THREE.MathUtils.degToRad(24)) * 10) / 900, 9);
    const ortho = cameraPixel(new THREE.OrthographicCamera(-8, 8, 5, -5, 0.1, 100), 1000);
    expect([ortho.pxPerDepth, ortho.pxFlat]).toEqual([0, 0.01]);
  });
});
