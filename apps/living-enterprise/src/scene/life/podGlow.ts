/**
 * The heartbeat on the pods (spec R-23): each pod's rim light blinks in its own team's rhythm, in the colour
 * of its status. No new mesh and no new draw call: the rims were already one merged "glow" mesh per floor
 * (PodMarkers.tsx); here that mesh gets its own material, and the vertex shader finds which pod a vertex
 * belongs to from the pod's footprint (uniform array) and takes that pod's tint (uniform array). The CPU
 * writes twelve vec4 a frame, never a buffer.
 *
 *   uPodRect[i]  x, z, half width, half depth of pod i in the floor's space; z = 0 means "no such pod"
 *   uPodFloor[i] the floor pod i stands on. Pods of different floors share plan positions (R3 DENSITY: fourteen pods on three
 *                floors), so each floor's rim material only reads the pods of its own floor (`podGlowMaterial(floor)`).
 *   uPodTint[i]  rgb of the status colour, a = how much of it shows now (the beat, 0 = the rim's own colour)
 *   uCalm        1 … CALM_MIN: the rims dim when the office is quiet
 */
import * as THREE from "three";
import { PULSE_HEX } from "../sharedUniforms";
import type { PulseStatus } from "@/domain/types";

export const MAX_POD_LIGHTS = 16;
/** Most of the status colour a beat adds to the rim (the rim keeps its team colour between beats). */
export const BEAT_STRENGTH = 0.7;
/** Reduced motion: no blinking, the rim holds this much of its status colour. */
export const STILL_STRENGTH = 0.3;

export interface PodGlowUniforms {
  uPodRect: { value: THREE.Vector4[] };
  uPodTint: { value: THREE.Vector4[] };
  uPodFloor: { value: number[] };
  uCalm: { value: number };
}

export const POD_GLOW: PodGlowUniforms = {
  uPodRect: { value: Array.from({ length: MAX_POD_LIGHTS }, () => new THREE.Vector4(0, 0, 0, 0)) },
  uPodTint: { value: Array.from({ length: MAX_POD_LIGHTS }, () => new THREE.Vector4(1, 1, 1, 0)) },
  uPodFloor: { value: Array.from({ length: MAX_POD_LIGHTS }, () => -1) },
  uCalm: { value: 1 },
};

/** Footprints of the pods in the floor's space, in pod order; the rest are cleared. */
export function setPodRects(rects: readonly { x: number; z: number; w: number; d: number; floor: number }[]): void {
  for (let i = 0; i < MAX_POD_LIGHTS; i++) {
    const r = rects[i];
    // A little more than the rim's own half-size (the rim is drawn 0.1 m inside the rug).
    POD_GLOW.uPodRect.value[i].set(r ? r.x : 0, r ? r.z : 0, r ? r.w / 2 + 0.06 : 0, r ? r.d / 2 + 0.06 : 0);
    POD_GLOW.uPodFloor.value[i] = r ? r.floor : -1;
  }
}

const _c = new THREE.Color();
/** Sets pod i's tint: the status colour and the share of it showing now. A pod beyond twelve is not tinted. */
export function setPodTint(i: number, status: PulseStatus, share: number): void {
  if (i < 0 || i >= MAX_POD_LIGHTS) return;
  _c.set(PULSE_HEX[status]);
  POD_GLOW.uPodTint.value[i].set(_c.r, _c.g, _c.b, share);
}

const materials = new Map<number, THREE.MeshBasicMaterial>();

/** The rim material of one floor: vertex colours as before (building/finishes.ts "glow"), plus the tint of the pods on that floor. */
export function podGlowMaterial(floor: number): THREE.MeshBasicMaterial {
  const hit = materials.get(floor);
  if (hit) return hit;
  const m = new THREE.MeshBasicMaterial({ vertexColors: true, toneMapped: false });
  m.customProgramCacheKey = () => "le-pod-glow";
  m.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, POD_GLOW, { uGlowFloor: { value: floor } });
    shader.vertexShader = shader.vertexShader
      .replace("void main() {", `uniform vec4 uPodRect[${MAX_POD_LIGHTS}];\nuniform vec4 uPodTint[${MAX_POD_LIGHTS}];\nuniform float uPodFloor[${MAX_POD_LIGHTS}];\nuniform float uGlowFloor;\nuniform float uCalm;\nvoid main() {`)
      .replace("#include <color_vertex>", `#include <color_vertex>
  {
    vec3 podTint = vec3(1.0);
    float podK = 0.0;
    for (int i = 0; i < ${MAX_POD_LIGHTS}; i++) {
      vec4 r = uPodRect[i];
      if (r.z > 0.0 && abs(uPodFloor[i] - uGlowFloor) < 0.5 && abs(position.x - r.x) <= r.z && abs(position.z - r.y) <= r.w) { podTint = uPodTint[i].rgb; podK = uPodTint[i].a; }
    }
    vColor.rgb = mix(vColor.rgb * uCalm, podTint * 1.35, podK);
  }`);
  };
  materials.set(floor, m);
  return m;
}