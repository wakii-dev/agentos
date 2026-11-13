// @vitest-environment node
/**
 * Seated at the head of the department (demo/namedPeople.ts), on the real rig (public/models/worker.glb): the arms close to the body and
 * the forearms on the desk, the hands folded and lying on its top, nothing of the arms through the desk or the torso, the shoulders
 * square and the face level on the room, whatever the moment of the clip.
 */
import { readFileSync } from "node:fs";
import { beforeAll, describe, expect, it } from "vitest";
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { HEAD_OF_TECH, HEAD_OF_TECH_ID, NAMED_POSES } from "@/demo/namedPeople";
import { HEAD_Y } from "./anchors";
import { EXEC_DESK } from "./building/pieces/executive";
import { seatedHeadZ } from "./figureProfile";
import { buildFigure, driveFigure, type Figure } from "./humanRig";

let gltf: { scene: THREE.Group; animations: THREE.AnimationClip[] };
beforeAll(async () => {
  const buf = readFileSync("public/models/worker.glb");
  const ab = buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength);
  gltf = await new Promise((res, rej) => new GLTFLoader().parse(ab, "", res as never, rej));
}, 30_000);

/** Him at a moment of the clip, the seat at the origin, facing +z; y over the platform's top. */
function seated(clock: number): Figure {
  const f = buildFigure(gltf.scene, gltf.animations, HEAD_OF_TECH, false);
  for (const a of Object.values(f.actions)) a.play();
  const pose = { ...NAMED_POSES.get(HEAD_OF_TECH_ID)!, x: 0, z: 0, yaw: 0 };
  for (let i = 0; i < 4; i++) driveFigure(f, { pose, state: "IDLE", human: true, clock: clock + i * 0.05, dt: 0.05, animate: true, lookYaw: null, far: false, hold: 1, viewer: new THREE.Vector3(0, 1.6, 3.6) });
  f.root.updateMatrixWorld(true);
  f.body.skeleton.update();
  f.body.updateWorldMatrix(true, false);
  return f;
}

/** His vertices as drawn, by the bone that moves them most. */
function region(f: Figure, re: RegExp): THREE.Vector3[] {
  const g = f.body.geometry;
  const idx = g.getAttribute("skinIndex");
  const wgt = g.getAttribute("skinWeight");
  const names = f.body.skeleton.bones.map((b) => b.name);
  const out: THREE.Vector3[] = [];
  for (let i = 0; i < idx.count; i++) {
    let best = 0;
    let bw = -1;
    for (let k = 0; k < 4; k++) { const w = wgt.getComponent(i, k); if (w > bw) { bw = w; best = idx.getComponent(i, k); } }
    if (re.test(names[best] ?? "")) out.push(f.body.getVertexPosition(i, new THREE.Vector3()).applyMatrix4(f.body.matrixWorld));
  }
  return out;
}
const at = (b: THREE.Bone) => b.getWorldPosition(new THREE.Vector3());
const min = (v: THREE.Vector3[], k: "x" | "y" | "z") => Math.min(...v.map((p) => p[k]));
const max = (v: THREE.Vector3[], k: "x" | "y" | "z") => Math.max(...v.map((p) => p[k]));

describe.each([0, 2.3, 5.1, 9.7])("hands folded on the desk, on the real rig, at clip time %d", (clock) => {
  it("keeps the upper arms by the ribs: elbows no wider than the shoulders, nothing flared", () => {
    const { bones } = seated(clock);
    for (const [upper, fore] of [[bones.upperL, bones.foreL], [bones.upperR, bones.foreR]] as const) {
      expect(Math.abs(at(fore).x)).toBeLessThan(0.23);
      expect(Math.abs(at(fore).x) - Math.abs(at(upper).x)).toBeLessThan(0.04);
      // The upper arm hangs nearly straight down.
      expect(at(upper).y - at(fore).y).toBeGreaterThan(0.22);
    }
  });

  it("lays the forearms and the hands on the desk's top, not through it, in front of his body", () => {
    const f = seated(clock);
    const forearms = region(f, /forearm/);
    const hands = region(f, /(hand|f_|thumb|palm)/);
    const onDesk = [...forearms, ...hands].filter((v) => v.z > EXEC_DESK.back);
    expect(min(onDesk, "y")).toBeGreaterThan(EXEC_DESK.topY - 0.004);
    // Resting: the lowest of them within a few centimetres of the top.
    expect(min(onDesk, "y")).toBeLessThan(EXEC_DESK.topY + 0.03);
    expect(min(hands, "z")).toBeGreaterThan(max(region(f, /spine00[23]/), "z") + 0.1);
  });

  it("folds the hands over each other, across the middle", () => {
    const f = seated(clock);
    const left = region(f, /(hand|f_|thumb|palm).*L$/);
    const right = region(f, /(hand|f_|thumb|palm).*R$/);
    // Each reaches past the middle into the other's side, right over left.
    expect(min(left, "x")).toBeLessThan(0);
    expect(max(right, "x")).toBeGreaterThan(0);
    expect(at(f.bones.handR).y).toBeGreaterThan(at(f.bones.handL).y);
  });

  it("keeps the forearms off the torso: their inner side stays in front of his chest", () => {
    const f = seated(clock);
    const torso = region(f, /spine|shoulder|breast/);
    for (const v of region(f, /forearm/)) {
      // Across the front of the body (at the sides the elbow lies against the ribs, behind the arm): its front at this height and side.
      const near = Math.abs(v.x) < 0.13 ? torso.filter((t) => Math.abs(t.x - v.x) < 0.04 && Math.abs(t.y - v.y) < 0.04) : [];
      if (near.length) expect(v.z).toBeGreaterThan(max(near, "z") - 0.005);
    }
  });

  it("sits square and faces the room, the head where the markers think it is", () => {
    const f = seated(clock);
    expect(Math.abs(at(f.bones.upperL).z - at(f.bones.upperR).z)).toBeLessThan(0.025);
    const m = new THREE.Matrix4().multiplyMatrices(f.headSpace.bone.matrixWorld, f.headSpace.boneInverse);
    const face = new THREE.Vector3(0, 0, 1).transformDirection(m);
    expect(Math.abs(Math.atan2(face.x, face.z))).toBeLessThan(0.14);
    expect(Math.abs(Math.asin(face.y))).toBeLessThan(0.12);
    const head = f.headSpace.centre.clone().applyMatrix4(m);
    // Sitting up, he is a little taller than the anchor's figure at a keyboard: enough for the reticle's cone and the walker's aim.
    expect(Math.abs(head.y - HEAD_Y.a)).toBeLessThan(0.09);
    expect(Math.abs(head.z - seatedHeadZ())).toBeLessThan(0.12);
  });
});
