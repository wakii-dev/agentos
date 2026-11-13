// @vitest-environment node
import { describe, expect, it } from "vitest";
import * as THREE from "three";
import { BPM_MAX, BPM_MIN } from "@/engine/pulse";
import { PULSE_HEX } from "../sharedUniforms";
import { BREATH_MAX_S, BREATH_MIN_S, LIGHT_TAU_S, advanceBreath, breath, breathPeriodS, easeLight, lightShare } from "./calmLight";
import { BEAT_STRENGTH, STILL_STRENGTH, newPodLight, stepPodLight } from "./podGlow";

const FRAME_S = 1 / 60;

/**
 * Opposing changes of at least `step` per second of a sampled light (the WCAG 2.3.1 way of counting: a flash is a
 * pair of them), and its largest change in one frame.
 */
function lightRhythm(samples: readonly number[], step: number): { flashesPerS: number; maxFrameStep: number } {
  let dir = 0;
  let lo = samples[0];
  let hi = samples[0];
  let turns = 0;
  let maxFrameStep = 0;
  for (let i = 1; i < samples.length; i++) {
    const v = samples[i];
    maxFrameStep = Math.max(maxFrameStep, Math.abs(v - samples[i - 1]));
    if (dir !== 1 && v - lo >= step) { turns++; dir = 1; hi = v; lo = v; continue; }
    if (dir !== -1 && hi - v >= step) { turns++; dir = -1; hi = v; lo = v; continue; }
    if (dir === 1) hi = Math.max(hi, v); else if (dir === -1) lo = Math.min(lo, v); else { hi = Math.max(hi, v); lo = Math.min(lo, v); }
  }
  return { flashesPerS: turns / 2 / (samples.length * FRAME_S), maxFrameStep };
}

describe("the breath", () => {
  it("is a raised cosine: dark at 0, full at half a breath, smooth at both ends", () => {
    expect(breath(0)).toBe(0);
    expect(breath(0.5)).toBeCloseTo(1, 12);
    expect(breath(1)).toBeCloseTo(0, 12);
    expect(breath(0.01)).toBeLessThan(0.002);
  });

  it("never comes faster than one breath every BREATH_MIN_S, whatever the heartbeat; at rest the slowest", () => {
    for (let bpm = 0; bpm <= 1000; bpm += 7) {
      expect(breathPeriodS(bpm)).toBeGreaterThanOrEqual(BREATH_MIN_S);
      expect(breathPeriodS(bpm)).toBeLessThanOrEqual(BREATH_MAX_S);
    }
    expect(breathPeriodS(0)).toBe(BREATH_MAX_S);
    expect(breathPeriodS(BPM_MIN)).toBeGreaterThan(breathPeriodS(BPM_MAX));
    expect(1 / BREATH_MIN_S).toBeLessThan(3 / 2);
  });

  it("a change of rhythm changes the pace, not the place in the breath (no jump)", () => {
    const a = advanceBreath(0.3, FRAME_S, breathPeriodS(BPM_MIN));
    const b = advanceBreath(0.3, FRAME_S, breathPeriodS(BPM_MAX));
    // No more apart than one frame of the fastest breath moves (π / BREATH_MIN_S per second at its steepest).
    expect(Math.abs(breath(a) - breath(b))).toBeLessThanOrEqual((Math.PI / BREATH_MIN_S) * FRAME_S);
    // A hidden tab coming back (a 5 s frame) moves the breath no further than a quarter second would.
    expect(advanceBreath(0, 5, BREATH_MIN_S)).toBeCloseTo(0.25 / BREATH_MIN_S, 12);
  });
});

describe("a light following a state", () => {
  it("fades to a new level over about a second and never overshoots", () => {
    let v = 0;
    const seen: number[] = [];
    for (let t = 0; t < 5; t += FRAME_S) { v = easeLight(v, 1, FRAME_S, false); seen.push(v); }
    expect(seen[0]).toBeLessThan(0.05);
    expect(seen[Math.round(LIGHT_TAU_S / FRAME_S) - 1]).toBeCloseTo(1 - Math.exp(-1), 1);
    expect(Math.max(...seen)).toBeLessThanOrEqual(1);
    expect(v).toBe(1);
  });

  it("a hitch does not turn the fade into a cut; reduced motion applies a change at once", () => {
    expect(lightShare(2, false)).toBeLessThan(0.4);
    expect(lightShare(FRAME_S, true)).toBe(1);
    expect(easeLight(0, 1, FRAME_S, true)).toBe(1);
  });
});

describe("the heartbeat on a pod's rim (stepPodLight)", () => {
  const healthyFast = { status: "healthy" as const, bpm: BPM_MAX, amplitude: 1 };
  const run = (pulse: Parameters<typeof stepPodLight>[1] | ((t: number) => Parameters<typeof stepPodLight>[1]), seconds: number, reduced = false) => {
    const l = newPodLight();
    const out: number[] = [];
    for (let t = 0; t < seconds; t += FRAME_S) out.push(stepPodLight(l, typeof pulse === "function" ? pulse(t) : pulse, FRAME_S, reduced));
    return { light: l, out };
  };

  it("at the fastest beat breathes at most once every BREATH_MIN_S, with no step in a frame (was a lub-dub blink, up to 4.4 a second)", () => {
    const { out } = run(healthyFast, 30);
    const r = lightRhythm(out.slice(240), 0.05);
    expect(r.flashesPerS).toBeLessThanOrEqual(1 / BREATH_MIN_S + 0.01);
    expect(r.maxFrameStep).toBeLessThan(0.02);
    expect(Math.max(...out)).toBeLessThanOrEqual(BEAT_STRENGTH + 1e-9);
  });

  it("a change of status, load or rhythm fades in; losing the data fades the rim back to its own colour", () => {
    const { light, out } = run((t) => (t < 6 ? healthyFast : t < 12 ? { status: "abnormal", bpm: BPM_MIN, amplitude: 0.3 } : null), 18);
    expect(lightRhythm(out, 0.05).maxFrameStep).toBeLessThan(0.02);
    expect(out[out.length - 1]).toBeLessThan(0.002);
    expect(light.color.getHex()).toBe(new THREE.Color(PULSE_HEX.abnormal).getHex());
  });

  it("with reduced motion holds a still share of its status colour", () => {
    const { out } = run(healthyFast, 3, true);
    expect(new Set(out)).toEqual(new Set([STILL_STRENGTH]));
  });
});
