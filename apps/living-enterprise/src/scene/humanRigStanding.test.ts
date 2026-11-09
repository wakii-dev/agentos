// @vitest-environment node
/**
 * Office life on the real rig (public/models/worker.glb), its clips playing as in PersonFigure (office-life request 2):
 * a person on a 0.53 m stool sits ON its cushion, not 8 cm into it, with the feet still on the floor; standing still,
 * the arms hang at ease instead of the idle clip's stiff A-pose; at a pantry counter the coffee is in the right hand.
 * The body is read from its own vertices, skinned on the CPU as the GPU skins them.
 */
import { readFileSync } from "node:fs";
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { beforeAll, describe, expect, it } from "vitest";
import { DEMO_HUMANS } from "@/demo/humans";
import type { WorkerPose } from "./encounterPose";
import { NO_CUE } from "./figureProfile";
import { buildFigure, driveFigure, type Figure } from "./humanRig";
import { CHAIR_SEAT_Y, seatLift } from "./humanRigStanding";
import { STOOL_SEAT_Y } from "./officeLife/spots";

let gltf: { scene: THREE.Group; animations: THREE.AnimationClip[] };
beforeAll(async () => {
  const buf = readFileSync("public/models/worker.glb");
  const ab = buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength);
  gltf = await new Promise((res, rej) => new GLTFLoader().parse(ab, "", res as never, rej));
}, 30_000);

const BASE: WorkerPose = { x: 0, z: 0, yaw: 0, stand: 0, stride: null, activity: "desk", look: null, carrying: false, speech: null, callPartner: null };

/** Built and driven as PersonFigure drives a figure in full, for a few frames. */
function posed(pose: WorkerPose, person = DEMO_HUMANS[0], clock = 2, animate = true): Figure {
  const f = buildFigure(gltf.scene, gltf.animations, person, false);
  for (const a of Object.values(f.actions)) a.play();
  for (let i = 0; i < 8; i++) driveFigure(f, { pose, state: "IDLE", human: true, clock: clock + i * 0.05, dt: 0.05, animate, lookYaw: null, far: false, hold: 1, viewer: new THREE.Vector3(2, 2, 5), cue: NO_CUE });
  f.root.updateMatrixWorld(true);
  return f;
}

/** The body's vertices as drawn whose main bone matches (world). */
function points(f: Figure, bone: RegExp): THREE.Vector3[] {
  const g = f.body.geometry;
  const idx = g.getAttribute("skinIndex");
  const wgt = g.getAttribute("skinWeight");
  const names = f.body.skeleton.bones.map((b) => b.name);
  const out: THREE.Vector3[] = [];
  f.body.skeleton.update();
  f.body.updateWorldMatrix(true, false);
  for (let i = 0; i < idx.count; i++) {
    let best = 0;
    let bw = -1;
    for (let k = 0; k < 4; k++) { const w = wgt.getComponent(i, k); if (w > bw) { bw = w; best = idx.getComponent(i, k); } }
    if (bone.test(names[best] ?? "")) out.push(f.body.getVertexPosition(i, new THREE.Vector3()).applyMatrix4(f.body.matrixWorld));
  }
  return out;
}

/** The underside of the seated body: its lowest point within 12 cm of the hips in plan (m over the floor). */
function seatContact(f: Figure): number {
  const hips = f.body.skeleton.getBoneByName("DEF-hips")!.getWorldPosition(new THREE.Vector3());
  const under = points(f, /hips|spine$|thigh/).filter((p) => Math.hypot(p.x - hips.x, p.z - hips.z) < 0.12);
  return Math.min(...under.map((p) => p.y));
}
const lowestFoot = (f: Figure) => Math.min(...points(f, /foot|toe/).map((p) => p.y));

/** The upper arm's angle from hanging straight down (rad), and the wrist's height (m over the floor). */
function arm(f: Figure, side: "L" | "R"): { fromVertical: number; wristY: number } {
  const [upper, fore, hand] = side === "L" ? [f.bones.upperL, f.bones.foreL, f.bones.handL] : [f.bones.upperR, f.bones.foreR, f.bones.handR];
  const s = upper.getWorldPosition(new THREE.Vector3());
  const e = fore.getWorldPosition(new THREE.Vector3());
  return { fromVertical: e.clone().sub(s).angleTo(new THREE.Vector3(0, -1, 0)), wristY: hand.getWorldPosition(new THREE.Vector3()).y };
}

describe("seat height", () => {
  it("raises a seated person by a seat's height over a desk chair's, by how far they sit; a desk chair raises nobody", () => {
    expect(STOOL_SEAT_Y - CHAIR_SEAT_Y).toBeCloseTo(0.085, 6);
    expect(seatLift(null)).toBe(0);
    expect(seatLift(BASE)).toBe(0);
    expect(seatLift({ seatY: STOOL_SEAT_Y, stand: 0 })).toBeCloseTo(0.085, 6);
    expect(seatLift({ seatY: STOOL_SEAT_Y, stand: 0.5 })).toBeCloseTo(0.0425, 6);
    expect(seatLift({ seatY: STOOL_SEAT_Y, stand: 1 })).toBe(0);
    expect(seatLift({ seatY: 0.3, stand: 0 })).toBe(0);
  });

  it("seats the hips on the cushion it sits on, a desk chair or a stool, and keeps the feet on the floor", () => {
    for (const person of DEMO_HUMANS.slice(0, 4)) {
      // The seated clip's own frame (as made for the desk chair): the underside on the cushion it sits on.
      for (const [seatY, pose] of [[CHAIR_SEAT_Y, BASE], [STOOL_SEAT_Y, { ...BASE, seatY: STOOL_SEAT_Y }]] as const) {
        const f = posed(pose, person, 0, false);
        const contact = seatContact(f);
        // On it: at most 1 cm into the cushion (cloth), at most 2.5 cm over it (it was 7.5 cm into a stool).
        expect(contact, `${person.id} on ${seatY}`).toBeGreaterThan(seatY - 0.01);
        expect(contact, `${person.id} on ${seatY}`).toBeLessThan(seatY + 0.025);
        expect(Math.abs(lowestFoot(f)), `${person.id} feet on ${seatY}`).toBeLessThan(0.005);
      }
      // As the idle clip moves: a stool raises the body by exactly its extra height, and the feet stay where a desk chair has them.
      for (const clock of [2, 7.3]) {
        const chair = posed(BASE, person, clock);
        const stool = posed({ ...BASE, seatY: STOOL_SEAT_Y }, person, clock);
        expect(seatContact(stool) - seatContact(chair), `${person.id} at ${clock}`).toBeCloseTo(STOOL_SEAT_Y - CHAIR_SEAT_Y, 2);
        expect(Math.abs(lowestFoot(stool) - lowestFoot(chair)), `${person.id} feet at ${clock}`).toBeLessThan(0.002);
      }
    }
  });
});

describe("standing at ease", () => {
  it("hangs both arms relaxed at the sides while standing still to listen, not the idle clip's A-pose", () => {
    for (const person of DEMO_HUMANS.slice(0, 4)) for (const clock of [2, 7.3]) {
      const f = posed({ ...BASE, stand: 1, activity: "listening" }, person, clock);
      const hips = f.body.skeleton.getBoneByName("DEF-hips")!.getWorldPosition(new THREE.Vector3()).y;
      for (const side of ["L", "R"] as const) {
        const a = arm(f, side);
        expect(a.fromVertical, `${person.id} ${side} at ${clock}`).toBeLessThan(0.3);
        // The hand hangs about hip height, not held up and out.
        expect(Math.abs(a.wristY - hips), `${person.id} ${side} wrist at ${clock}`).toBeLessThan(0.12);
      }
      expect(f.mug.visible, person.id).toBe(false);
    }
  });

  it("holds a coffee in the right hand at a counter, at the waist or at the lips, and the left arm at ease", () => {
    for (const clock of [2, 2.4, 3.1, 4.6]) {
      const f = posed({ ...BASE, stand: 1, activity: "listening", mug: true }, DEMO_HUMANS[0], clock);
      expect(f.mug.visible).toBe(true);
      const mug = f.mug.getWorldPosition(new THREE.Vector3());
      expect(mug.distanceTo(f.bones.handR.getWorldPosition(new THREE.Vector3())), `mug in hand at ${clock}`).toBeLessThan(0.09);
      expect(mug.y, `mug height at ${clock}`).toBeGreaterThan(1.0);
      expect(mug.y, `mug height at ${clock}`).toBeLessThan(1.6);
      expect(arm(f, "L").fromVertical, `left arm at ${clock}`).toBeLessThan(0.3);
    }
  });
});
