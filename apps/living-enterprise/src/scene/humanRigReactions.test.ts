// @vitest-environment node
/**
 * Hands raised to the head, on the real rig (public/models/worker.glb), its clips playing as in PersonFigure, and the
 * real hair mesh. A wave and a cheer stay out of the hair (review 2026-11-08: "a hand clips the hair"); the hair's
 * surface is read from the hair mesh itself, not from the ellipsoid the rig keeps clear of. The FAILED pose and its
 * reaction are a chin rest (led-2: a hand to the temple was tried twice and read as a head-scratch or a hand through
 * the skull): the near hand under the chin, touching it and not in the jaw, the mouth left clear, the head only a
 * little bowed. The skin is read from the body mesh's own head vertices.
 */
import { readFileSync } from "node:fs";
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { beforeAll, describe, expect, it } from "vitest";
import { DEMO_WORKERS } from "@/demo/workers";
import type { WorkerState } from "@/domain/types";
import { hairStyleOf } from "./figureLook";
import { NO_CUE, type Cue, type Reaction } from "./figureProfile";
import { buildFigure, driveFigure, type Figure } from "./humanRig";

let gltf: { scene: THREE.Group; animations: THREE.AnimationClip[] };
beforeAll(async () => {
  const buf = readFileSync("public/models/worker.glb");
  const ab = buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength);
  gltf = await new Promise((res, rej) => new GLTFLoader().parse(ab, "", res as never, rej));
}, 30_000);

/** One worker of each hair volume (figureLook.ts `hairStyleOf`: 0.85, 1.1, 1.35), with and without a fringe where the roster has it. */
function sample(): typeof DEMO_WORKERS {
  const seen = new Map<string, (typeof DEMO_WORKERS)[number]>();
  for (const w of DEMO_WORKERS) { const [, , volume, fringe] = hairStyleOf(w); const k = `${volume}|${fringe}`; if (!seen.has(k)) seen.set(k, w); }
  return [...seen.values()];
}

/**
 * The hair's outer surface round the head, by direction: the furthest hair vertex within a few degrees of it. The hair's
 * directions and distances from the centre are taken once (the sweep runs per hand point: allocating per pair made the
 * test hit its 5 s timeout under a full parallel run).
 */
function hairSurface(f: Figure): (centre: THREE.Vector3, p: THREE.Vector3) => number {
  f.hair.updateWorldMatrix(true, false);
  const pos = f.hair.geometry.getAttribute("position");
  const pts = Array.from({ length: pos.count }, (_, i) => new THREE.Vector3().fromBufferAttribute(pos, i).applyMatrix4(f.hair.matrixWorld));
  const cos = Math.cos(THREE.MathUtils.degToRad(8));
  let from: THREE.Vector3 | null = null;
  const dirs = new Float32Array(pts.length * 3);
  const lens = new Float32Array(pts.length);
  const dir = new THREE.Vector3();
  return (centre, p) => {
    if (!from || !from.equals(centre)) {
      from = centre.clone();
      pts.forEach((v, i) => { dir.copy(v).sub(centre); lens[i] = dir.length(); dir.divideScalar(lens[i]); dirs[i * 3] = dir.x; dirs[i * 3 + 1] = dir.y; dirs[i * 3 + 2] = dir.z; });
    }
    dir.copy(p).sub(centre).normalize();
    let r = 0;
    for (let i = 0; i < lens.length; i++) if (dirs[i * 3] * dir.x + dirs[i * 3 + 1] * dir.y + dirs[i * 3 + 2] * dir.z > cos) r = Math.max(r, lens[i]);
    return r;
  };
}

/** The body's vertices as drawn whose main bone matches, skinned on the CPU as the GPU skins it. */
function bodyPoints(f: Figure, bone: RegExp): THREE.Vector3[] {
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
    if (!bone.test(names[best] ?? "")) continue;
    out.push(f.body.getVertexPosition(i, new THREE.Vector3()).applyMatrix4(f.body.matrixWorld));
  }
  return out;
}

/** The hands as drawn: every hand and finger vertex (`side` "L" or "R" for one hand). */
const handPoints = (f: Figure, side = "") => bodyPoints(f, new RegExp(`(hand|f_|thumb).*${side}$`));

/** The head's rest frame this frame (model rest space → world) and its centre, world. */
function headFrame(f: Figure): { m: THREE.Matrix4; centre: THREE.Vector3 } {
  f.root.updateMatrixWorld(true);
  const m = new THREE.Matrix4().multiplyMatrices(f.headSpace.bone.matrixWorld, f.headSpace.boneInverse);
  return { m, centre: f.headSpace.centre.clone().applyMatrix4(m) };
}

/** How far inside the hair the deepest hand point is (m; 0 when every point is outside), and the gap from the hair to the nearest one (m). */
function deepestInHair(f: Figure): number {
  return handAndHair(f).deepest;
}

function handAndHair(f: Figure): { deepest: number; gap: number } {
  const { centre } = headFrame(f);
  const surface = hairSurface(f);
  let worst = 0;
  let gap = Infinity;
  for (const p of handPoints(f)) {
    const r = surface(centre, p);
    if (r > 0) { worst = Math.max(worst, r - p.distanceTo(centre)); gap = Math.min(gap, p.distanceTo(centre) - r); }
  }
  return { deepest: worst, gap };
}

/**
 * One hand against the face (head frame, m from the head box's centre): how deep it goes into the skin (the head's
 * own vertices within 12° of each hand point, from the centre), the gap to the nearest skin vertex (the head is rings a
 * few centimetres apart, so touching reads as under 1.5 cm), its top over the jaw, the hand points in front of the
 * mouth, and the wrist's height.
 */
function handOnFace(f: Figure, side: "L" | "R"): { depth: number; gap: number; overMouth: number; wristY: number; elbowBelowWrist: boolean } {
  const { m, centre } = headFrame(f);
  const mi = m.clone().invert();
  const skin = bodyPoints(f, /head/).map((h) => { const d = h.clone().sub(centre); const len = d.length(); return { h, dir: d.divideScalar(len), len }; });
  const cos = Math.cos(THREE.MathUtils.degToRad(12));
  let depth = 0;
  let gap = Infinity;
  let overMouth = 0;
  for (const p of handPoints(f, side)) {
    const d = p.clone().sub(centre);
    const len = d.length();
    d.divideScalar(len);
    let r = 0;
    for (const s of skin) { if (s.dir.dot(d) > cos) r = Math.max(r, s.len); gap = Math.min(gap, s.h.distanceTo(p)); }
    depth = Math.max(depth, r - len);
    const q = p.clone().applyMatrix4(mi).sub(f.headSpace.centre);
    if (Math.abs(q.x) < 0.045 && q.z > 0.04 && q.y > -0.105) overMouth++;
  }
  const [hand, fore] = side === "L" ? [f.bones.handL, f.bones.foreL] : [f.bones.handR, f.bones.foreR];
  const wrist = hand.getWorldPosition(new THREE.Vector3());
  const wristY = wrist.clone().applyMatrix4(mi).y - f.headSpace.centre.y;
  return { depth, gap, overMouth, wristY, elbowBelowWrist: fore.getWorldPosition(new THREE.Vector3()).y < wrist.y };
}

/** Built as PersonFigure builds and starts it: its clips play, so it sits as it does at the desk. */
function figure(w: (typeof DEMO_WORKERS)[number]): Figure {
  const f = buildFigure(gltf.scene, gltf.animations, w, false);
  for (const a of Object.values(f.actions)) a.play();
  return f;
}

function drive(f: Figure, state: WorkerState, viewer: THREE.Vector3, reaction: Reaction | null, frames: number): void {
  const cue: Cue = reaction ? { reaction, u: 0.5, s: 0.4, towards: null, face: "neutral" } : NO_CUE;
  for (let i = 0; i < frames; i++) {
    driveFigure(f, { pose: null, state, human: false, clock: 3 + i * 0.05, dt: 0.05, animate: true, lookYaw: null, far: false, hold: 1, viewer, cue, granted: true, towardsYaw: reaction === "wave" ? (viewer.x > 0 ? 0.6 : -0.6) : null });
  }
}

describe("a hand raised to the head keeps out of the hair", () => {
  const viewers = [new THREE.Vector3(2.5, 1.4, 2), new THREE.Vector3(-2.5, 1.4, 2)];

  it("through the wave and the cheer, either side, every hair volume", () => {
    const bad: string[] = [];
    for (const w of sample()) for (const v of viewers) for (const [state, reaction] of [["IDLE", "wave"], ["COMPLETED", "cheer"]] as const) {
      const f = figure(w);
      drive(f, state, v, reaction, 30);
      const d = deepestInHair(f);
      if (d > 0.002) bad.push(`${w.id} ${reaction}, viewer x ${v.x}: ${(d * 1000).toFixed(1)} mm into the hair`);
    }
    expect(bad).toEqual([]);
  });

  it("FAILED, as a pose and through its reaction, every hair volume, the viewer anywhere: a chin rest on the viewer's side", () => {
    const bad: string[] = [];
    // Behind and in front of the figure (it faces +z), to either side.
    const around = [...viewers, new THREE.Vector3(2.5, 1.4, -2), new THREE.Vector3(-2.5, 1.4, -2)];
    for (const w of sample()) for (const v of around) for (const reaction of [null, "scratch"] as const) {
      const f = figure(w);
      drive(f, "FAILED", v, reaction, reaction ? 30 : 6);
      const at = `${w.id} ${reaction ?? "pose"} viewer ${v.x},${v.z}`;
      const { m, centre } = headFrame(f);
      // The raised hand is the one on the viewer's side, in the figure's own frame: its arm is seen and never crosses the face.
      const viewerSide = Math.sign(f.root.worldToLocal(v.clone()).x - f.root.worldToLocal(centre.clone()).x);
      const side = viewerSide > 0 ? "L" : "R";
      const other = side === "L" ? f.bones.handR : f.bones.handL;
      const raised = side === "L" ? f.bones.handL : f.bones.handR;
      if (raised.getWorldPosition(new THREE.Vector3()).y < other.getWorldPosition(new THREE.Vector3()).y + 0.1) { bad.push(`${at}: the hand on the viewer's side is not the raised one`); continue; }
      const h = handOnFace(f, side);
      if (h.depth > 0.003) bad.push(`${at}: ${(h.depth * 1000).toFixed(1)} mm into the face`);
      if (h.gap > 0.015) bad.push(`${at}: ${(h.gap * 1000).toFixed(1)} mm off the face (not resting on the chin)`);
      if (h.overMouth > 0) bad.push(`${at}: ${h.overMouth} hand points in front of the mouth`);
      if (h.wristY > -f.headSpace.radii.y) bad.push(`${at}: the wrist is level with the face (${(h.wristY * 1000).toFixed(0)} mm from the head's centre), not under the chin`);
      if (!h.elbowBelowWrist) bad.push(`${at}: the elbow is not down towards the desk`);
      // A soft bow: the head's up within 0.25 rad of the vertical (0.36 with the old 0.46 rad pitch: the neck looked stretched).
      const tilt = new THREE.Vector3(0, 1, 0).transformDirection(m).angleTo(new THREE.Vector3(0, 1, 0));
      if (tilt > 0.25) bad.push(`${at}: the head is bowed ${tilt.toFixed(2)} rad`);
    }
    expect(bad).toEqual([]);
  });
});
