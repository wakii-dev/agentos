// @vitest-environment node
/** The head a figure draws, for the bar over it (drawnHead.ts): found under its own group, followed when it moves or is rebuilt. */
import * as THREE from "three";
import { describe, expect, it } from "vitest";
import { drawnHeadXZ } from "./drawnHead";

function figure(id: string, joint: string, at: [number, number, number]): THREE.Group {
  const g = new THREE.Group();
  g.name = `worker-${id}`;
  const hips = new THREE.Object3D();
  const head = new THREE.Object3D();
  head.name = joint;
  head.position.set(...at);
  hips.add(head);
  g.add(hips);
  return g;
}

describe("the drawn head", () => {
  it("is the rigged model's head bone or the procedural figure's head joint, in plan, as last drawn", () => {
    const scene = new THREE.Scene();
    scene.add(figure("a", "DEF-head", [1, 1.2, 2]), figure("b", "avatar-head", [-3, 1.1, 0.5]));
    scene.updateMatrixWorld(true);
    const out = new THREE.Vector3(9, 9, 9);
    expect(drawnHeadXZ(scene, "a", out, 0)).toBe(true);
    expect([out.x, out.z]).toEqual([1, 2]);
    expect(drawnHeadXZ(scene, "b", out, 0)).toBe(true);
    expect([out.x, out.z]).toEqual([-3, 0.5]);
  });

  it("follows the figure when it leans, and finds it again once it is rebuilt", () => {
    const scene = new THREE.Scene();
    const first = figure("c", "DEF-head", [0, 1.2, 0]);
    scene.add(first);
    scene.updateMatrixWorld(true);
    const out = new THREE.Vector3();
    expect(drawnHeadXZ(scene, "c", out, 1_000)).toBe(true);
    first.children[0].children[0].position.x = 0.12;
    scene.updateMatrixWorld(true);
    drawnHeadXZ(scene, "c", out, 1_001);
    expect(out.x).toBeCloseTo(0.12, 9);
    scene.remove(first);
    scene.add(figure("c", "DEF-head", [5, 1.2, 5]));
    scene.updateMatrixWorld(true);
    expect(drawnHeadXZ(scene, "c", out, 10_000)).toBe(true);
    expect([out.x, out.z]).toEqual([5, 5]);
  });

  it("says so when no figure is drawn, and leaves the anchor's position as it was", () => {
    const scene = new THREE.Scene();
    const out = new THREE.Vector3(7, 0, 7);
    expect(drawnHeadXZ(scene, "nobody", out, 20_000)).toBe(false);
    expect([out.x, out.z]).toEqual([7, 7]);
  });
});
