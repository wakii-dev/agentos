import { describe, expect, it } from "vitest";
import * as THREE from "three";
import { PRESET_POSE } from "@/engine/presets";
import { CLEAR_FOR_S, FADE_PER_S, HOLD_ASIDE_S, fadeMaterial, fadeStage, ghostOf, occludes, STEPPED_ASIDE, stepAsideGoal, type AsideState, type View } from "./occluders";

/** The shaders a material compiles to, without a renderer. */
function compiled(m: THREE.Material): { vertexShader: string; fragmentShader: string } {
  const shader = { uniforms: {}, vertexShader: THREE.ShaderLib.standard.vertexShader, fragmentShader: THREE.ShaderLib.standard.fragmentShader };
  m.onBeforeCompile(shader as unknown as THREE.WebGLProgramParametersWithUniforms, {} as THREE.WebGLRenderer);
  return shader;
}

// Gate 6B blind review: a column in front of the floor-1 camera showed as a dotted see-through ghost.
describe("how an occluder steps aside", () => {
  it("ends not drawn at all, never as a faint ghost", () => {
    expect(STEPPED_ASIDE).toBe(0);
    expect(fadeStage(STEPPED_ASIDE)).toBe("gone");
    expect(fadeStage(1)).toBe("solid");
    expect(fadeStage(0.5)).toBe("fading");
  });

  it("fades with real alpha, without a screen-door pattern", () => {
    const solid = fadeMaterial({ color: "#8e867b" });
    const ghost = ghostOf(solid);
    expect(compiled(solid).fragmentShader).not.toMatch(/discard|gl_FragCoord/);
    expect(compiled(ghost).fragmentShader).not.toMatch(/discard|gl_FragCoord/);
    expect(compiled(ghost).fragmentShader).toMatch(/diffuseColor\.a \*= vFade/);
    expect(ghost.transparent).toBe(true);
    expect(ghost.depthWrite).toBe(false);
    expect(solid.transparent).toBe(false);
  });

  // final-fix review: columns held see-through, caught mid-fade in still frames and hovering while a sight line grazed them.
  it("is never held half there: a quick fade, and a goal that does not flicker while a sight line grazes it", () => {
    // Solid to gone within a quarter of a second at 60 fps.
    let level = 1;
    let frames = 0;
    while (fadeStage(level) !== "gone" && frames < 600) { level += (STEPPED_ASIDE - level) * (1 - Math.exp(-FADE_PER_S / 60)); frames++; }
    expect(frames / 60).toBeLessThanOrEqual(0.25);
    // A grazing line: in the way on every other check. Once aside it stays aside, never flipping back and forth.
    const st: AsideState = { goal: 1, asideAt: 0, clearSince: null };
    const goals: number[] = [];
    for (let i = 0; i < 40; i++) goals.push(stepAsideGoal(st, i % 2 === 0, i * 0.08));
    expect(new Set(goals.slice(0))).toEqual(new Set([STEPPED_ASIDE]));
    // Clear for good: back only after the hold and once clear for CLEAR_FOR_S in a row.
    const t0 = 40 * 0.08;
    stepAsideGoal(st, true, t0);
    expect(stepAsideGoal(st, false, t0 + 0.01)).toBe(STEPPED_ASIDE);
    expect(stepAsideGoal(st, false, t0 + 0.01 + CLEAR_FOR_S - 0.02)).toBe(STEPPED_ASIDE);
    expect(stepAsideGoal(st, false, t0 + 0.01 + CLEAR_FOR_S + 0.01)).toBe(1);
    // Just stepped aside: held for HOLD_ASIDE_S even if the view clears at once.
    const fresh: AsideState = { goal: 1, asideAt: 0, clearSince: null };
    stepAsideGoal(fresh, true, 10);
    expect(stepAsideGoal(fresh, false, 10.1)).toBe(STEPPED_ASIDE);
    expect(stepAsideGoal(fresh, false, 10 + HOLD_ASIDE_S - 0.01)).toBe(STEPPED_ASIDE);
    expect(stepAsideGoal(fresh, false, 10 + HOLD_ASIDE_S + 0.01)).toBe(1);
  });
});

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
