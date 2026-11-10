// @vitest-environment node
/**
 * Hands raised to the head, on the real rig (public/models/worker.glb), its clips playing as in PersonFigure, and the
 * real hair mesh. A wave and a cheer stay out of the hair (review 2026-11-08: "a hand clips the hair"); the hair's
 * surface is read from the hair mesh itself, not from the ellipsoid the rig keeps clear of. The FAILED pose and its
 * reaction raise no hand: a hand to the temple read as a head-scratch or a hand through the skull (led-2), the chin rest that
 * replaced it as choking (r3-2). A person concerned leans in to their screen, the head level on it, both hands at the desk;
 * and no hand comes near the throat in any state.
 */
import { readFileSync } from "node:fs";
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { beforeAll, describe, expect, it } from "vitest";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEMO_WORKERS } from "@/demo/workers";
import { WORKER_STATES, type WorkerState } from "@/domain/types";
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
});

/** The throat as drawn: half way up the neck, on its front. */
function throat(f: Figure): THREE.Vector3 {
  const { m } = headFrame(f);
  const neck = f.bones.neck.getWorldPosition(new THREE.Vector3());
  const head = f.bones.head.getWorldPosition(new THREE.Vector3());
  return neck.lerp(head, 0.5).addScaledVector(new THREE.Vector3(0, 0, 1).transformDirection(m), 0.03);
}

/** The nearest any hand point comes to the throat (m). */
const handToThroat = (f: Figure) => { const t = throat(f); return Math.min(...handPoints(f).map((p) => p.distanceTo(t))); };

/** A hand this close to the throat reads as a hand at the throat (m): about a palm's length. */
const THROAT_CLEAR_M = 0.12;

describe("FAILED reads as a person concerned, looking at their screen, hands at the desk (r3-2)", () => {
  const around = [new THREE.Vector3(2.5, 1.4, 2), new THREE.Vector3(-2.5, 1.4, 2), new THREE.Vector3(2.5, 1.4, -2), new THREE.Vector3(-2.5, 1.4, -2)];

  it("as a pose and through its reaction, every hair volume, the viewer anywhere", () => {
    const bad: string[] = [];
    for (const w of sample()) for (const v of around) for (const reaction of [null, "scratch"] as const) {
      const f = figure(w);
      drive(f, "FAILED", v, reaction, reaction ? 30 : 6);
      const at = `${w.id} ${reaction ?? "pose"} viewer ${v.x},${v.z}`;
      const { m, centre } = headFrame(f);
      // Both wrists at the desk: over its top (0.76 m), under the chest.
      for (const hand of [f.bones.handL, f.bones.handR]) {
        const y = hand.getWorldPosition(new THREE.Vector3()).y;
        if (y > 0.86) bad.push(`${at}: a wrist is raised to ${y.toFixed(2)} m`);
      }
      const clear = handToThroat(f);
      if (clear < 0.3) bad.push(`${at}: a hand ${clear.toFixed(2)} m from the throat`);
      // Upright on the neck: the head's up within 0.5 rad of the vertical, and no more rolled than a person's own bias.
      const up = new THREE.Vector3(0, 1, 0).transformDirection(m);
      if (up.angleTo(new THREE.Vector3(0, 1, 0)) > 0.5) bad.push(`${at}: the head is tipped ${up.angleTo(new THREE.Vector3(0, 1, 0)).toFixed(2)} rad`);
      if (Math.abs(up.x) > 0.2) bad.push(`${at}: the head leans sideways (${up.x.toFixed(2)})`);
      // Facing the screen ahead (+z), a little down, whichever side the viewer is on: never turned away to them.
      const face = new THREE.Vector3(0, 0, 1).transformDirection(m);
      if (face.z < 0.8) bad.push(`${at}: the face is turned away from the screen (z ${face.z.toFixed(2)})`);
      if (face.y > 0) bad.push(`${at}: looking above the screen (y ${face.y.toFixed(2)})`);
      if (centre.y < 1.1) bad.push(`${at}: slumped, the head at ${centre.y.toFixed(2)} m`);
    }
    expect(bad).toEqual([]);
  });

  it("lifts the brows, and does not smile", () => {
    const f = figure(sample()[0]);
    drive(f, "FAILED", around[0], null, 30);
    const face = f.uniforms.face.value;
    expect(face.z).toBeGreaterThan(0.9);
    expect(face.y).toBeLessThan(0.05);
  });
});

describe("no hand comes near the throat", () => {
  const viewer = new THREE.Vector3(2.5, 1.4, 2);

  it("in any state, for digital workers through every reaction", () => {
    const bad: string[] = [];
    for (const state of WORKER_STATES) for (const reaction of [null, "wave", "cheer", "await", "scratch"] as const) {
      const f = figure(DEMO_WORKERS[0]);
      drive(f, state, viewer, reaction, 20);
      const d = handToThroat(f);
      if (d < THROAT_CLEAR_M) bad.push(`${state} ${reaction ?? "pose"}: ${d.toFixed(3)} m`);
    }
    expect(bad).toEqual([]);
  });

  it("for people at their desk habits, coffee and phone included, over a minute of the clock", () => {
    const bad: string[] = [];
    const seen = new Set<string>();
    for (const w of DEMO_HUMANS.slice(0, 8)) for (let t = 0; t < 60; t += 0.7) {
      const f = buildFigure(gltf.scene, gltf.animations, w, false);
      for (const a of Object.values(f.actions)) a.play();
      driveFigure(f, { pose: null, state: "IDLE", human: true, clock: t, dt: 0.05, animate: true, lookYaw: null, far: false, hold: 1, viewer, cue: NO_CUE });
      if (f.mug.visible) seen.add("coffee");
      if (f.phone.visible) seen.add("phone");
      const d = handToThroat(f);
      if (d < THROAT_CLEAR_M) bad.push(`${w.id} t ${t.toFixed(1)}${f.mug.visible ? " coffee" : ""}${f.phone.visible ? " phone" : ""}: ${d.toFixed(3)} m`);
    }
    expect(bad).toEqual([]);
    // The sweep did reach the raised hands it is about.
    expect([...seen].sort()).toEqual(["coffee", "phone"]);
  }, 60_000);
});
