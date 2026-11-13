/**
 * Stage 6B r2: the procedural figure is one skinned mesh per person (one draw call), opaque and
 * finished at both levels of detail, the far one cheaper. A digital worker carries its status LEDs
 * in the same draw call (owner design sheet 2026-11-08); a person carries none.
 */
import { describe, expect, it } from "vitest";
import * as THREE from "three";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEMO_WORKERS } from "@/demo/workers";
import { AVATAR_BONES, AVATAR_MAT, avatarLed, avatarMaterial, avatarSkin } from "./avatarSkin";
import { isHuman } from "./people";

const PEOPLE = [...DEMO_WORKERS, ...DEMO_HUMANS];
/**
 * Building a skin is real geometry work: the skin checks run on one person of every kind of figure
 * (ai, automation, human × build × glasses), which covers every code path, not on all seventy.
 */
const SAMPLE = [...new Map(PEOPLE.map((p) => [`${"kind" in p ? p.kind : "human"}|${p.look.build}|${p.look.glasses}`, p] as const)).values()];
const tris = (g: THREE.BufferGeometry) => (g.index ? g.index.count : g.getAttribute("position").count) / 3;
/** The fragment shader a figure material compiles to, without a renderer. */
function fragmentOf(m: THREE.MeshStandardMaterial): string {
  const shader = { uniforms: {}, vertexShader: THREE.ShaderLib.standard.vertexShader, fragmentShader: THREE.ShaderLib.standard.fragmentShader };
  m.onBeforeCompile(shader as unknown as THREE.WebGLProgramParametersWithUniforms, {} as THREE.WebGLRenderer);
  return shader.fragmentShader;
}

describe("the procedural figure's skin", () => {
  it("binds every vertex of every person to exactly one joint, at both levels of detail", () => {
    const loose: string[] = [];
    for (const p of SAMPLE) {
      for (const [lod, g] of Object.entries(avatarSkin(p, false))) {
        const idx = g.getAttribute("skinIndex").array;
        const wgt = g.getAttribute("skinWeight").array;
        if (idx.length !== g.getAttribute("position").count * 4) loose.push(`${p.id}/${lod}: ${idx.length / 4} bound of ${g.getAttribute("position").count}`);
        for (let i = 0; i < idx.length; i += 4) {
          if (wgt[i] !== 1 || wgt[i + 1] + wgt[i + 2] + wgt[i + 3] !== 0 || idx[i] >= AVATAR_BONES.length) { loose.push(`${p.id}/${lod} vertex ${i / 4}`); break; }
        }
      }
    }
    expect(loose).toEqual([]);
  });

  it("is lighter far away: at most 60% of the near triangles, and under 2,500 per person", () => {
    for (const p of SAMPLE) {
      const { near, far } = avatarSkin(p, false);
      expect(tris(far), p.id).toBeLessThanOrEqual(tris(near) * 0.6);
      expect(tris(far), p.id).toBeLessThan(2500);
    }
  });

  it("lights its LEDs only on digital workers, in the figure's one material (no lit part, no second draw call)", () => {
    for (const p of SAMPLE) {
      const m = avatarMaterial(p, false);
      expect(fragmentOf(m).includes("fallbackLed(vViewPosition.z)"), p.id).toBe(!isHuman(p));
      expect(avatarLed(m) !== null, p.id).toBe(!isHuman(p));
      if (isHuman(p)) expect(m, p.id).toBe(AVATAR_MAT);
    }
  });

  it("is opaque for everyone, offline or not", () => {
    for (const p of PEOPLE) for (const offline of [false, true]) {
      const m = avatarMaterial(p, offline);
      expect(m.transparent, p.id).toBe(false);
      expect(m.opacity).toBe(1);
    }
  });
});
