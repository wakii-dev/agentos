/**
 * n8ao's `configureHalfResTargets` writes a new half-res target and downsample quad over the old ones on every
 * reconfigure without freeing them (P1-5). The patch frees what it replaces, so one of each stays on the GPU.
 */
// @vitest-environment node
import * as THREE from "three";
import { describe, expect, it } from "vitest";
import { fixHalfResTargets, type AOPass } from "./aoHalfRes";

/** n8ao 2.0.1's behaviour, reduced: each configure builds a fresh target and quad, never freeing the previous ones. */
function fakePass() {
  const quads: { disposed: boolean; dispose(): void }[] = [];
  const pass = {
    width: 800, height: 600,
    depthDownsampleTarget: null as THREE.WebGLRenderTarget | null,
    depthDownsampleQuad: null as { disposed: boolean; dispose(): void } | null,
    configureHalfResTargets() {
      this.depthDownsampleTarget = new THREE.WebGLRenderTarget(this.width / 2, this.height / 2, { count: 2 });
      const q = { disposed: false, dispose() { this.disposed = true; } };
      quads.push(q);
      this.depthDownsampleQuad = q;
    },
    setSize() {},
  };
  return { pass, quads };
}

function trackDisposal(t: THREE.WebGLRenderTarget, freed: Set<THREE.WebGLRenderTarget>) {
  t.addEventListener("dispose", () => freed.add(t));
}

describe("fixHalfResTargets", () => {
  it("frees every target and quad n8ao replaces; only the live ones stay", () => {
    const { pass, quads } = fakePass();
    pass.configureHalfResTargets();
    const freed = new Set<THREE.WebGLRenderTarget>();
    const built: THREE.WebGLRenderTarget[] = [];
    const original = pass.configureHalfResTargets.bind(pass);
    pass.configureHalfResTargets = () => { original(); built.push(pass.depthDownsampleTarget!); trackDisposal(pass.depthDownsampleTarget!, freed); };
    built.push(pass.depthDownsampleTarget!);
    trackDisposal(pass.depthDownsampleTarget!, freed);

    fixHalfResTargets(pass as unknown as AOPass);
    const ours1 = pass.depthDownsampleTarget!;
    trackDisposal(ours1, freed);
    for (let i = 0; i < 3; i++) pass.configureHalfResTargets();
    const live = pass.depthDownsampleTarget!;

    // Every target n8ao built was replaced (by ours) and freed; ours from earlier rounds were freed too.
    for (const t of built) expect(freed.has(t), "an n8ao target left on the GPU").toBe(true);
    expect(freed.has(ours1)).toBe(true);
    expect(freed.has(live)).toBe(false);
    expect(live.textures).toHaveLength(2);
    expect(live.textures[0].format).toBe(THREE.RedFormat);
    // One quad per configure; all but the live one freed.
    expect(quads.filter((q) => !q.disposed)).toEqual([pass.depthDownsampleQuad]);
  });

  it("patches a pass once", () => {
    const { pass } = fakePass();
    fixHalfResTargets(pass as unknown as AOPass);
    const once = pass.configureHalfResTargets;
    fixHalfResTargets(pass as unknown as AOPass);
    expect(pass.configureHalfResTargets).toBe(once);
  });
});
