import { describe, expect, it } from "vitest";
import { PRESET_POSE } from "@/engine/presets";
import { occludes, type View } from "./occluders";

const pillar = { x: 0, z: -5, r: 0.39 };
const forward: [number, number] = [0, -1];

describe("what steps aside for the view", () => {
  it("fades what stands between the camera and someone on show", () => {
    const view: View = { camera: [0, 10], forward, subjects: [[0, -10]] };
    expect(occludes(pillar, view)).toBe(true);
  });

  it("leaves alone what is behind the subject, or well to the side of the line", () => {
    expect(occludes(pillar, { camera: [0, 10], forward, subjects: [[0, 2]] })).toBe(false);
    expect(occludes({ ...pillar, x: 4 }, { camera: [0, 10], forward, subjects: [[0, -10]] })).toBe(false);
  });

  it("fades something right in front of the lens even with nobody behind it, but not one behind the lens", () => {
    expect(occludes(pillar, { camera: [0, -1], forward, subjects: [] })).toBe(true);
    expect(occludes(pillar, { camera: [0, -9], forward, subjects: [] })).toBe(false);
  });

  it("does not ghost anything standing clear in the default view", () => {
    const { position: p, target: q } = PRESET_POSE["executive-overview"];
    const len = Math.hypot(q[0] - p[0], q[2] - p[2]);
    const view: View = { camera: [p[0], p[2]], forward: [(q[0] - p[0]) / len, (q[2] - p[2]) / len], subjects: [] };
    expect(occludes({ x: 7.75, z: -14.6, r: 0.39 }, view)).toBe(false);
  });
});
