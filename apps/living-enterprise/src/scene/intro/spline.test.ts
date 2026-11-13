// @vitest-environment node
/**
 * The intro camera's tracks are C2: position, velocity and acceleration continuous across every join,
 * at rest with zero acceleration at both ends. Checked on samples of the position alone (finite
 * differences), the way a viewer sees it; the same check flags a C1 track (a cubic Hermite through the
 * same keys), so it has teeth.
 */
import { describe, expect, it } from "vitest";
import { joinSpikes, sampled } from "./smoothness";
import { buildTrack, keySlope, type TrackKey } from "./spline";

/** Uneven spacing, a corner, a climb, a reversal: what a camera way looks like. */
const KEYS: TrackKey[] = [
  { t: 0, v: [0, 2, 10] },
  { t: 1.4, v: [3, 2.2, 6] },
  { t: 2.0, v: [3.5, 2.4, 2] },
  { t: 4.5, v: [-6, 6.5, 1] },
  { t: 5.1, v: [-7, 6.6, 3] },
  { t: 8, v: [2, 3, 14] },
];

/** A C1-only track through the same keys: cubic Hermite with the same velocities. */
function cubicHermite(keys: TrackKey[]) {
  const track = buildTrack(keys);
  const vel = keys.map((k) => track.velocity(k.t));
  return (t: number): number[] => {
    let i = 0;
    while (i < keys.length - 2 && t >= keys[i + 1].t) i++;
    const a = keys[i];
    const b = keys[i + 1];
    const h = b.t - a.t;
    const u = Math.min(1, Math.max(0, (t - a.t) / h));
    const h00 = 2 * u ** 3 - 3 * u ** 2 + 1;
    const h10 = u ** 3 - 2 * u ** 2 + u;
    const h01 = -2 * u ** 3 + 3 * u ** 2;
    const h11 = u ** 3 - u ** 2;
    return a.v.map((_, c) => h00 * a.v[c] + h10 * h * vel[i][c] + h01 * b.v[c] + h11 * h * vel[i + 1][c]);
  };
}

const norm = (v: number[]) => Math.hypot(...v);
const sub = (a: number[], b: number[]) => a.map((x, i) => x - b[i]);
const sampledAt = (at: (t: number) => number[], t: number) => sampled(at, t);
const joinJumps = (at: (t: number) => number[], keys: TrackKey[]) => joinSpikes(at, keys.slice(1, -1).map((k) => k.t), keys[0].t, keys[keys.length - 1].t, 0.002);

describe("intro camera track", () => {
  const track = buildTrack(KEYS);
  const at = (t: number) => track.sample(t);

  it("passes every key at its time", () => {
    for (const k of KEYS) expect(norm(sub(track.sample(k.t), [...k.v]))).toBeLessThan(1e-9);
  });

  it("starts and stops at rest with no acceleration (an eased start and stop)", () => {
    for (const t of [KEYS[0].t, KEYS[KEYS.length - 1].t]) {
      expect(norm(track.velocity(t))).toBeLessThan(1e-9);
      expect(norm(track.acceleration(t))).toBeLessThan(1e-9);
    }
  });

  it("has no jump in velocity or acceleration across a join (C2), sampled from positions", () => {
    const { dv, da } = joinJumps(at, KEYS);
    expect(dv).toBeLessThan(1.25);
    expect(da).toBeLessThan(1.25);
  });

  it("the same check catches a C1 track: a cubic Hermite through the same keys jumps in acceleration", () => {
    expect(joinJumps(cubicHermite(KEYS), KEYS).da).toBeGreaterThan(5);
  });

  it("matches its analytic derivatives", () => {
    for (let t = 0.3; t < 7.8; t += 0.37) {
      const s = sampledAt(at, t);
      expect(norm(sub(s.v, track.velocity(t)))).toBeLessThan(1e-3 * (1 + norm(s.v)));
      expect(norm(sub(s.a, track.acceleration(t)))).toBeLessThan(2e-2 * (1 + norm(s.a)));
    }
  });

  it("reproduces steady motion exactly", () => {
    const line = buildTrack([{ t: 0, v: [0] }, { t: 1, v: [1], vel: [1] }, { t: 3, v: [3], vel: [1] }, { t: 4, v: [4] }]);
    for (let t = 1; t <= 3; t += 0.25) expect(line.sample(t)[0]).toBeCloseTo(t, 12);
  });

  it("holds a `rest` key still and honours a given velocity", () => {
    const k = buildTrack([{ t: 0, v: [0] }, { t: 1, v: [2], rest: true }, { t: 2, v: [3], vel: [0.5] }, { t: 3, v: [5] }]);
    expect(k.velocity(1)[0]).toBeCloseTo(0, 12);
    expect(k.velocity(2)[0]).toBeCloseTo(0.5, 12);
  });

  it("never takes a monotone channel past a key, nor backs up a free one entering a slow stretch", () => {
    // Fast runs into slow ones and back, with uneven spacing (seeded, so the case is the same every run).
    let seed = 7;
    const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
    let bad = 0;
    for (let trial = 0; trial < 200; trial++) {
      let t = 0;
      let v = 0;
      const keys: TrackKey[] = [{ t: 0, v: [0, 0] }];
      for (let i = 0; i < 6; i++) { t += 0.1 + rnd() * 3; v += rnd() < 0.3 ? rnd() * 0.05 : rnd() * 20; keys.push({ t, v: [v, v] }); }
      const k = buildTrack(keys, ["free", "monotone"]);
      let last = [-Infinity, -Infinity];
      for (let s = 0; s <= t; s += t / 2000) {
        const p = k.sample(s);
        if (p[0] < last[0] - 1e-9 || p[1] < last[1] - 1e-9 || p[1] > v + 1e-9) bad++;
        last = p;
      }
    }
    expect(bad).toBe(0);
  });

  it("keySlope: Bessel mean, capped where the motion keeps its direction; monotone stops at a turn", () => {
    expect(keySlope(1, 1, 1, 1)).toBe(1);
    expect(keySlope(10, 1, 1, 1)).toBe(2);
    expect(keySlope(1, -1, 1, 1)).toBe(0);
    expect(keySlope(2, -1, 1, 1)).toBe(0.5);
    expect(keySlope(2, -1, 1, 1, "monotone")).toBe(0);
  });

  it("rejects keys out of order", () => {
    expect(() => buildTrack([{ t: 0, v: [0] }, { t: 0, v: [1] }])).toThrow();
  });
});
