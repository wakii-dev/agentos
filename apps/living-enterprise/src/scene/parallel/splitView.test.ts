/**
 * The split pass (spec R-26): with the split on, two passes into the one frame buffer, left half then right
 * half, the right camera alone seeing the simulated layer, the shadow map updated by the first pass only, and
 * the buffer and the pass put back as they were. Split off, exactly one ordinary pass.
 */
import { afterEach, describe, expect, it } from "vitest";
import * as THREE from "three";
import { SIMULATED_LAYER, SplitRenderPass, splitView } from "./splitView";

interface Call { camera: THREE.Camera; mask: number; viewport: number[]; scissor: number[]; scissorTest: boolean; shadows: boolean; aspect: number }

function fakeRenderer() {
  const calls: Call[] = [];
  let target: THREE.WebGLRenderTarget | null = null;
  const renderer = {
    shadowMap: { autoUpdate: true },
    setRenderTarget(rt: THREE.WebGLRenderTarget | null) { target = rt; },
    render(_scene: THREE.Scene, camera: THREE.PerspectiveCamera) {
      calls.push({ camera, mask: camera.layers.mask, viewport: target!.viewport.toArray(), scissor: target!.scissor.toArray(), scissorTest: target!.scissorTest, shadows: renderer.shadowMap.autoUpdate, aspect: camera.aspect });
    },
    getClearAlpha: () => 1,
    getClearColor: (c: THREE.Color) => c,
    setClearColor() {},
    setClearAlpha() {},
    clear() {},
  };
  return { renderer: renderer as unknown as THREE.WebGLRenderer, calls };
}

function setup() {
  const main = new THREE.PerspectiveCamera(48, 1440 / 900, 0.25, 12000);
  main.position.set(3, 8, 14);
  main.lookAt(0, 0, 0);
  const pass = new SplitRenderPass(new THREE.Scene(), main);
  const buffer = new THREE.WebGLRenderTarget(1441, 900);
  return { main, pass, buffer, ...fakeRenderer() };
}

afterEach(() => { splitView.on = false; });

describe("SplitRenderPass", () => {
  it("split off: one ordinary pass with the rig's camera", () => {
    const { main, pass, buffer, renderer, calls } = setup();
    pass.render(renderer, buffer, buffer);
    expect(calls).toHaveLength(1);
    expect(calls[0].camera).toBe(main);
    expect(calls[0].scissorTest).toBe(false);
  });

  it("split on: left half then right half, the simulated layer only on the right, one shadow update", () => {
    const { main, pass, buffer, renderer, calls } = setup();
    splitView.on = true;
    pass.render(renderer, buffer, buffer);
    expect(calls).toHaveLength(2);
    const [l, r] = calls;
    expect(l.viewport).toEqual([0, 0, 720, 900]);
    expect(l.scissor).toEqual([0, 0, 720, 900]);
    expect(r.viewport).toEqual([720, 0, 721, 900]);
    expect(l.scissorTest && r.scissorTest).toBe(true);
    expect(l.mask & (1 << SIMULATED_LAYER)).toBe(0);
    expect(r.mask & (1 << SIMULATED_LAYER)).not.toBe(0);
    expect(r.mask & 1).toBe(1);
    expect(l.aspect).toBeCloseTo(720 / 900, 6);
    expect(r.aspect).toBeCloseTo(721 / 900, 6);
    expect(l.shadows).toBe(true);
    expect(r.shadows).toBe(false);
    // Both halves see from the rig's camera.
    for (const c of calls) {
      expect(c.camera.position.distanceTo(main.position)).toBeLessThan(1e-9);
      expect(c.camera.quaternion.angleTo(main.quaternion)).toBeLessThan(1e-6);
    }
    // Put back: the buffer whole, no scissor, the pass on the rig's camera, shadows as they were.
    expect(buffer.viewport.toArray()).toEqual([0, 0, 1441, 900]);
    expect(buffer.scissorTest).toBe(false);
    expect(renderer.shadowMap.autoUpdate).toBe(true);
    expect(pass.skipShadowMapUpdate).toBe(false);
    expect(pass.clearPass.enabled).toBe(true);
    expect(main.layers.mask & (1 << SIMULATED_LAYER)).toBe(0);
  });
});
