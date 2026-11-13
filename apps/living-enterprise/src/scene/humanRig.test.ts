/**
 * The held drive (PersonFigure: beyond the nearest people the pose is recomputed one frame in `hold`).
 * Gate 6B e2e, floors.spec: a floor coming into view mounts its people; one whose first frame fell
 * between updates was held before it had ever been posed, so it kept the model's own world matrices,
 * at the origin, and was drawn on the ground floor (`y 0.00…1.82 outside floor 1`).
 */
import { describe, expect, it } from "vitest";
import * as THREE from "three";
import { disposeFigure, holdsPose } from "./humanRig";

/** The frames `driveFigure` holds, from a figure as built (tick = its phase, never driven) over `n` frames. */
function heldFrames(phaseTick: number, hold: number, n: number): boolean[] {
  const f = { tick: phaseTick, driven: false };
  const out: boolean[] = [];
  for (let i = 0; i < n; i++) {
    f.tick++;
    const held = holdsPose(f, true, hold);
    if (!held) f.driven = true;
    out.push(held);
  }
  return out;
}

describe("humanRig: holding a seated figure's pose", () => {
  it("never holds a figure on its first frame, whatever its phase and hold: it is posed under its desk before anything is held", () => {
    for (const hold of [4, 8]) for (let tick = 0; tick < 16; tick++) expect(heldFrames(tick, hold, 1), `hold ${hold}, tick ${tick}`).toEqual([false]);
  });

  it("once posed, holds between updates: one frame in `hold` is recomputed", () => {
    const frames = heldFrames(3, 8, 1 + 16).slice(1);
    expect(frames.filter((h) => !h)).toHaveLength(2);
    expect(frames.filter((h) => h)).toHaveLength(14);
  });

  it("holds nothing on a full drive, nor anyone away from the desk", () => {
    expect(heldFrames(5, 1, 10).some(Boolean)).toBe(false);
    expect(holdsPose({ tick: 3, driven: true }, false, 8)).toBe(false);
    expect(holdsPose({ tick: 3, driven: true }, true, 8)).toBe(true);
  });
});

describe("humanRig: freeing a figure", () => {
  it("frees its material and its skeleton's bone texture, and stops its clips (P1-4: bone textures were never freed)", () => {
    const bones = [new THREE.Bone(), new THREE.Bone()];
    bones[0].add(bones[1]);
    const skeleton = new THREE.Skeleton(bones);
    skeleton.computeBoneTexture();
    const boneTexture = skeleton.boneTexture!;
    let textureFreed = 0;
    boneTexture.addEventListener("dispose", () => { textureFreed++; });
    const material = new THREE.MeshStandardMaterial();
    let materialFreed = 0;
    material.addEventListener("dispose", () => { materialFreed++; });
    const body = new THREE.SkinnedMesh(new THREE.BufferGeometry(), material);
    body.bind(skeleton);
    const mixer = new THREE.AnimationMixer(body);
    let stopped = 0;
    mixer.stopAllAction = () => { stopped++; return mixer; };
    disposeFigure({ mixer, material, body });
    expect({ textureFreed, materialFreed, stopped, boneTexture: skeleton.boneTexture }).toEqual({ textureFreed: 1, materialFreed: 1, stopped: 1, boneTexture: null });
    // StrictMode cleans up and mounts the same figure again: a second call is harmless.
    expect(() => disposeFigure({ mixer, material, body })).not.toThrow();
  });
});
