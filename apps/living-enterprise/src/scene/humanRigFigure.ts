/**
 * The figure the rig builds and drives (humanRig.ts `buildFigure` / `driveFigure`): its shape, the pose-hold rule, the
 * label rise, and how it is freed. Split out of humanRig.ts for its size budget (G5); humanRig.ts re-exports all of it.
 */
import type * as THREE from "three";
import type { WorkerState } from "@/domain/types";
import type { FigureUniforms } from "./figureShader";
import type { ClipName, HeadBias } from "./humanRigParts";
import type { CharacterState, HeadSpace } from "./humanRigReactions";

export interface Bones {
  spine: THREE.Bone; chest: THREE.Bone; neck: THREE.Bone; head: THREE.Bone;
  thighL: THREE.Bone; shinL: THREE.Bone; footL: THREE.Bone; toeL: THREE.Bone;
  thighR: THREE.Bone; shinR: THREE.Bone; footR: THREE.Bone; toeR: THREE.Bone;
  upperL: THREE.Bone; foreL: THREE.Bone; handL: THREE.Bone;
  upperR: THREE.Bone; foreR: THREE.Bone; handR: THREE.Bone;
  shoulderL: THREE.Bone; shoulderR: THREE.Bone;
}

export interface Figure {
  root: THREE.Group;
  body: THREE.SkinnedMesh;
  mixer: THREE.AnimationMixer;
  actions: Record<ClipName, THREE.AnimationAction>;
  weights: Record<ClipName, number>;
  bones: Bones;
  /** Heel to toe in the rest pose, with the sole flat on the floor. */
  footRest: THREE.Vector3;
  /** Where the fingers begin: aiming the hand needs a point along it. */
  fingersR: THREE.Bone;
  fingersL: THREE.Bone;
  /** A few vertices of each hand (humanRigReactions.ts `handProbes`): a hand raised to the head keeps them clear of the hair. */
  probesR: readonly number[];
  probesL: readonly number[];
  /** The head as the hands must keep clear of it (humanRigReactions.ts). */
  headSpace: HeadSpace;
  doc: THREE.Mesh;
  pen: THREE.Mesh;
  phone: THREE.Mesh;
  /** A person's coffee, in hand for the coffee habit (KINDS: people only). */
  mug: THREE.Mesh;
  headset: THREE.Mesh;
  /** Hair, ears and glasses: drawn near by only (PersonFigure), the hair painted on the scalp beyond. */
  hair: THREE.Mesh;
  /** The bones posed after the mixer, and what the mixer last gave them. */
  posed: THREE.Bone[];
  clipPose: THREE.Quaternion[];
  material: THREE.MeshStandardMaterial;
  /** Who this is (the blink rhythm is theirs). */
  id: string;
  /** The face and, on a digital worker, the LEDs (figureShader.ts). */
  uniforms: FigureUniforms;
  /** The state the LEDs last showed (they are set again only when it changes). */
  ledState: WorkerState | null;
  /** The character's cosmetic easing (humanRigReactions.ts). */
  character: CharacterState;
  /** Stable per person: nobody moves in unison. */
  phase: number;
  /** Their own head yaw, pitch and roll at the desk (humanRigParts.headBiasOf). */
  headBias: HeadBias;
  tick: number;
  frozen: boolean; // this frame left the pose as it was (far, seated): nothing to recompute (viewCull.ts)
  /** Posed at least once: its world matrices hang under its desk (until then they are the model's, at the origin). */
  driven: boolean;
}

/**
 * Does this frame hold the figure's last pose (skeleton and world matrices frozen, viewCull.ts)? Only
 * at the desk, on a held drive, between updates, and never before its first update: a figure just
 * mounted (a floor coming into view) still has the model's own matrices, at the origin, so holding it
 * would draw a floor-1 person at ground-floor height until its first update (Gate 6B e2e, floors.spec).
 */
export function holdsPose(f: Pick<Figure, "tick" | "driven">, atDesk: boolean, hold: number): boolean {
  return f.driven && atDesk && hold > 1 && f.tick % hold !== 0;
}

/** Sit/stand height for labels above the head. */
export function standRise(stand: number): number {
  return 0.46 * Math.sin((stand * Math.PI) / 2);
}

/**
 * Frees what one figure owns on the GPU when it unmounts (P1-4): its material, and its skeleton's bone texture, which
 * three.js builds per skeleton and never frees on its own. The geometry and the detail meshes are shared and cached
 * (figureLook.ts), so they stay. Safe to call twice and to draw again after (StrictMode runs a cleanup and mounts the
 * same figure again): three.js rebuilds the bone texture on the next draw.
 */
export function disposeFigure(f: Pick<Figure, "mixer" | "material" | "body">): void {
  f.mixer.stopAllAction();
  f.material.dispose();
  f.body.skeleton.dispose();
}
