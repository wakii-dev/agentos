/**
 * The tower's crown light (spec R-23 via T-14): a slim band of light along the head of the top floor's
 * curtain wall, back and sides, that beats with the whole company (`SHARED_UNIFORMS.uPulse`, written by the
 * life layer every frame: 0..1, 0 with reduced motion). Subtle on purpose: the band sits at 55 % and rises to
 * 100 % on a beat. Emissive only, no light source; one mesh, one draw call, on the top floor in full view.
 * Dims with X-Ray like the rest of the building. Pure three.js.
 */
import * as THREE from "three";
import { CEILING_CLEAR } from "@/engine/levels";
import { SHARED_UNIFORMS } from "../sharedUniforms";
import { HALF_D, HALF_W } from "./plan";

/** Under the curtain wall's head rail (H − 0.08 … H), inside the glass. */
export const CROWN_Y = CEILING_CLEAR - 0.13;
const INSET = 0.1;
const T = 0.035;
const COLOR = "#ffe3bf";
/** At rest and at the top of a beat. */
export const CROWN_REST = 0.55;
export const CROWN_PEAK = 1.0;

/** The band in the storey's local space: back wall, then both sides up to `zFront` (the section line when cut). */
export function crownGeometry(zFront: number): THREE.BufferGeometry {
  const parts: THREE.BufferGeometry[] = [];
  const bar = (w: number, d: number, x: number, z: number) => parts.push(new THREE.BoxGeometry(w, T, d).translate(x, CROWN_Y, z));
  const z0 = -HALF_D + INSET;
  const z1 = zFront - INSET;
  bar(HALF_W * 2 - 2 * INSET, T, 0, z0);
  bar(T, z1 - z0, -HALF_W + INSET, (z0 + z1) / 2);
  bar(T, z1 - z0, HALF_W - INSET, (z0 + z1) / 2);
  const out = new THREE.BufferGeometry();
  const pos: number[] = [];
  for (const p of parts) {
    const g = p.toNonIndexed();
    pos.push(...(g.getAttribute("position").array as Float32Array));
    g.dispose();
    p.dispose();
  }
  out.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  out.computeBoundingBox();
  out.computeBoundingSphere();
  return out;
}

let material: THREE.MeshBasicMaterial | null = null;

/** One material: colour × (rest + (peak − rest) · uPulse) × (1 − 0.7 · uXray). A uniform, never a recompile. */
export function crownMaterial(): THREE.MeshBasicMaterial {
  if (material) return material;
  const m = new THREE.MeshBasicMaterial({ color: COLOR, toneMapped: false });
  m.onBeforeCompile = (shader) => {
    shader.uniforms.uPulse = SHARED_UNIFORMS.uPulse;
    shader.uniforms.uXray = SHARED_UNIFORMS.uXray;
    shader.fragmentShader = `uniform float uPulse;\nuniform float uXray;\n${shader.fragmentShader}`.replace(
      "#include <dithering_fragment>",
      `#include <dithering_fragment>\n  gl_FragColor.rgb *= (${CROWN_REST.toFixed(2)} + ${(CROWN_PEAK - CROWN_REST).toFixed(2)} * clamp(uPulse, 0.0, 1.0)) * (1.0 - 0.7 * uXray);`,
    );
  };
  m.customProgramCacheKey = () => "le-crown-1";
  material = m;
  return m;
}
