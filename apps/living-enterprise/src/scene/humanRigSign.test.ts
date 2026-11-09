// @vitest-environment node
/**
 * final-fix review (intro 05, the approval, raised twice): the pen stood up from the right hand's fingers past the face and,
 * that hand on the page's edge, read as a thin stick floating beside the head. The pen is on the page now: its tip on the
 * face the signer reads, its top never over the page's top edge nor near the head.
 * r3-2 (the same beat): the hands were a clawed, fused lump in front of the page and the head looked past it. On the real rig
 * (public/models/worker.glb), for a viewer anywhere and someone standing by: each hand takes its own edge, the fingers
 * coming over it by no more than a few centimetres, and the face is turned down to the page.
 */
import { readFileSync } from "node:fs";
import { beforeAll, describe, expect, it } from "vitest";
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { DEMO_HUMANS } from "@/demo/humans";
import type { WorkerPose } from "./encounterPose";
import { NO_CUE } from "./figureProfile";
import { buildFigure, driveFigure, type Figure } from "./humanRig";
import { PAGE_HALF_W_M, PEN_LEN_M, penOnPage } from "./humanRigSign";

/** A signer facing +z (left = +x), a page held up in front of the chest, leaned back like the rig's (showDoc tilt -0.62). */
function scene(flip: boolean) {
  const chest = new THREE.Vector3(0, 1.1, 0);
  const centre = new THREE.Vector3(0, 1.0, 0.32);
  const normal = new THREE.Vector3(0, 0, 1).applyAxisAngle(new THREE.Vector3(1, 0, 0), -0.62);
  // The page's face towards the signer is -normal here (it faces +z, away from them): either sign must give the same pen.
  return { chest, centre, normal: flip ? normal.clone().negate() : normal, left: new THREE.Vector3(1, 0, 0), head: new THREE.Vector3(0, 1.45, 0.05) };
}

describe("signing a held page", () => {
  it.each([false, true])("puts the pen's tip on the signer's face of the page and leans it back towards them (normal flipped: %s)", (flip) => {
    const s = scene(flip);
    const { tip, axis } = penOnPage(s.centre, s.normal, s.chest, s.left);
    // On the page's plane (within 5 mm), on the side towards the chest.
    const towards = s.normal.clone().multiplyScalar(s.normal.dot(s.chest.clone().sub(s.centre)) < 0 ? -1 : 1);
    expect(Math.abs(tip.clone().sub(s.centre).dot(towards))).toBeLessThan(0.005);
    expect(axis.dot(towards)).toBeGreaterThan(0.6);
    // Right of the centre (the signer's right is -x) and below it: the signature line.
    expect(tip.x).toBeLessThan(s.centre.x);
    expect(tip.y).toBeLessThan(s.centre.y);
  });

  it("keeps the pen's top under the page's top edge and well clear of the head", () => {
    const s = scene(false);
    const { tip, axis } = penOnPage(s.centre, s.normal, s.chest, s.left);
    const top = tip.clone().addScaledVector(axis, PEN_LEN_M);
    // The page is 0.297 m tall (A4), leaned back: its top edge about 0.12 m over its centre.
    expect(top.y).toBeLessThan(s.centre.y + 0.12);
    expect(top.distanceTo(s.head)).toBeGreaterThan(0.3);
  });
});

let gltf: { scene: THREE.Group; animations: THREE.AnimationClip[] };
beforeAll(async () => {
  const buf = readFileSync("public/models/worker.glb");
  const ab = buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength);
  gltf = await new Promise((res, rej) => new GLTFLoader().parse(ab, "", res as never, rej));
}, 30_000);

const BASE: WorkerPose = { x: 0, z: 0, yaw: 0, stand: 0, stride: null, activity: "desk", look: null, carrying: false, speech: null, callPartner: null };

function reader(activity: "reviewing" | "signing", viewer: THREE.Vector3, lookYaw: number | null): Figure {
  const f = buildFigure(gltf.scene, gltf.animations, DEMO_HUMANS[0], false);
  for (const a of Object.values(f.actions)) a.play();
  for (let i = 0; i < 8; i++) driveFigure(f, { pose: { ...BASE, activity, carrying: activity === "reviewing" }, state: "IDLE", human: true, clock: 3 + i * 0.05, dt: 0.05, animate: true, lookYaw, far: false, hold: 1, viewer, cue: NO_CUE });
  f.root.updateMatrixWorld(true);
  return f;
}

/** A hand's vertices as drawn, in the page's own frame (x across it, y up it, z through it). */
function handOnPage(f: Figure, side: "L" | "R"): THREE.Vector3[] {
  const g = f.body.geometry;
  const idx = g.getAttribute("skinIndex");
  const wgt = g.getAttribute("skinWeight");
  const names = f.body.skeleton.bones.map((b) => b.name);
  const re = new RegExp(`(hand|f_|thumb).*${side}$`);
  const inv = f.doc.matrixWorld.clone().invert();
  const out: THREE.Vector3[] = [];
  f.body.skeleton.update();
  f.body.updateWorldMatrix(true, false);
  for (let i = 0; i < idx.count; i++) {
    let best = 0;
    let bw = -1;
    for (let k = 0; k < 4; k++) { const w = wgt.getComponent(i, k); if (w > bw) { bw = w; best = idx.getComponent(i, k); } }
    if (re.test(names[best] ?? "")) out.push(f.body.getVertexPosition(i, new THREE.Vector3()).applyMatrix4(f.body.matrixWorld).applyMatrix4(inv));
  }
  return out;
}

/** The angle (rad) between where the face points and the page's centre. */
function gazeOff(f: Figure): number {
  const m = new THREE.Matrix4().multiplyMatrices(f.headSpace.bone.matrixWorld, f.headSpace.boneInverse);
  const eye = f.headSpace.centre.clone().applyMatrix4(m);
  return new THREE.Vector3(0, 0, 1).transformDirection(m).angleTo(f.doc.getWorldPosition(new THREE.Vector3()).sub(eye));
}

const VIEWERS = [new THREE.Vector3(2.5, 1.6, 2.5), new THREE.Vector3(-2.5, 1.6, 2.5), new THREE.Vector3(-2.5, 1.6, -2.5), new THREE.Vector3(0, 1.6, 4)];
/** How far a holding hand's fingers come over the page's edge (m). */
const OVER_EDGE_M = 0.05;

describe("reading and signing a held page, on the real rig (r3-2)", () => {
  it.each(VIEWERS.map((v) => [v.x, v.z, v] as const))("reading, viewer %d,%d: a hand on each edge, none over the page's middle, the page level across", (_x, _z, v) => {
    for (const lookYaw of [null, 1]) {
      const f = reader("reviewing", v, lookYaw);
      for (const [side, s] of [["L", 1], ["R", -1]] as const) {
        const pts = handOnPage(f, side);
        const across = pts.map((p) => p.x * s);
        // Each hand on its own side of the page, reaching past its edge and over it by a few centimetres.
        expect(Math.max(...across), side).toBeGreaterThan(PAGE_HALF_W_M);
        expect(Math.min(...across), side).toBeGreaterThan(PAGE_HALF_W_M - OVER_EDGE_M);
        // At the edge of the page, within its height, and close to its plane (fingers, not a hand floating by).
        const near = pts.filter((p) => Math.abs(p.x) < PAGE_HALF_W_M + 0.02);
        expect(near.length, side).toBeGreaterThan(0);
        for (const p of near) { expect(Math.abs(p.y), side).toBeLessThan(0.1485); expect(Math.abs(p.z), side).toBeLessThan(0.07); }
      }
      // Level across: its turn to the viewer does not lift one edge over the other.
      const across = new THREE.Vector3(1, 0, 0).applyQuaternion(f.doc.getWorldQuaternion(new THREE.Quaternion()));
      expect(Math.abs(across.y)).toBeLessThan(0.02);
    }
  });

  it.each(VIEWERS.map((v) => [v.x, v.z, v] as const))("the face goes down to the page, viewer %d,%d, whoever stands by", (_x, _z, v) => {
    for (const activity of ["reviewing", "signing"] as const) for (const lookYaw of [null, 1, -1]) {
      const f = reader(activity, v, lookYaw);
      expect(gazeOff(f), `${activity} ${lookYaw}`).toBeLessThan(0.3);
      // Bowed, not hinged at the shoulders: the head stays well over the seat.
      const m = new THREE.Matrix4().multiplyMatrices(f.headSpace.bone.matrixWorld, f.headSpace.boneInverse);
      expect(new THREE.Vector3(0, 1, 0).transformDirection(m).angleTo(new THREE.Vector3(0, 1, 0)), `${activity} ${lookYaw}`).toBeLessThan(0.9);
    }
  });

  it("signing: the left hand keeps the left edge, the right hand writes on the page's reader side", () => {
    const f = reader("signing", VIEWERS[0], null);
    const left = handOnPage(f, "L").map((p) => p.x);
    expect(Math.min(...left)).toBeGreaterThan(PAGE_HALF_W_M - OVER_EDGE_M);
    expect(f.pen.visible).toBe(true);
    const chest = f.doc.worldToLocal(f.bones.chest.getWorldPosition(new THREE.Vector3()));
    const reader_ = Math.sign(chest.z);
    const right = handOnPage(f, "R");
    // The whole writing hand is on the reader's side of the page, its fingers near the surface, none through it.
    expect(Math.min(...right.map((p) => p.z * reader_))).toBeGreaterThan(-0.002);
    expect(Math.min(...right.map((p) => Math.abs(p.z)))).toBeLessThan(0.04);
  });
});
