/**
 * One shared material per finish of the building's merged parts (building/batch.ts). Every material takes
 * its colour from the vertices, so one material serves every colour of fabric, timber or metal. PBR
 * standard materials with roughness and metalness per finish (owner: "siêu thực nhưng nhẹ"); the glass
 * is the physical material only on the floor in view (`near`), a plain transparent one elsewhere; the
 * lights are unlit and emissive, never light sources. Created on first use (the timber and the screens
 * are canvas textures, so they need a DOM).
 */
import * as THREE from "three";
import { makeDashboardTexture, makeRadialTexture, makeWoodTexture, withXray } from "../sceneMaterials";
import type { Finish } from "./batch";

const cache = new Map<string, THREE.Material>();

function make(finish: Finish, near: boolean): THREE.Material {
  const std = (p: THREE.MeshStandardMaterialParameters) => new THREE.MeshStandardMaterial({ vertexColors: true, ...p });
  switch (finish) {
    case "fabric": return std({ roughness: 0.93, metalness: 0, envMapIntensity: 0.35 });
    case "leather": return std({ roughness: 0.5, metalness: 0, envMapIntensity: 0.7 });
    case "wood": return std({ map: makeWoodTexture(), roughness: 0.58, metalness: 0, envMapIntensity: 0.6 });
    case "metal": return std({ roughness: 0.32, metalness: 0.88, envMapIntensity: 1.1 });
    case "stone": return std({ roughness: 0.28, metalness: 0.02, envMapIntensity: 0.9 });
    case "felt": return std({ roughness: 0.98, metalness: 0, envMapIntensity: 0.25 });
    case "foliage": return std({ roughness: 0.62, metalness: 0, side: THREE.DoubleSide, envMapIntensity: 0.5 });
    case "concrete": return std({ roughness: 0.82, metalness: 0.02, envMapIntensity: 0.5 });
    case "frame": return std({ roughness: 0.4, metalness: 0.7, envMapIntensity: 0.9 });
    // T-14: a warmer self-lit soffit (was #1c1610 × 0.5): the ceiling glows like plaster under warm cove light.
    case "soffit": return std({ roughness: 0.9, metalness: 0, emissive: new THREE.Color("#3a2817"), emissiveIntensity: 0.6, envMapIntensity: 0.3 });
    case "glass":
      return near
        ? new THREE.MeshPhysicalMaterial({ vertexColors: true, transparent: true, opacity: 0.1, roughness: 0.08, metalness: 0, reflectivity: 0.9, specularIntensity: 0.1, envMapIntensity: 1.2, side: THREE.DoubleSide, depthWrite: false })
        : new THREE.MeshStandardMaterial({ vertexColors: true, transparent: true, opacity: 0.12, roughness: 0.15, metalness: 0.1, side: THREE.DoubleSide, depthWrite: false });
    case "glow": return new THREE.MeshBasicMaterial({ vertexColors: true, toneMapped: false });
    case "screen": return new THREE.MeshBasicMaterial({ vertexColors: true, map: makeDashboardTexture(), toneMapped: false });
    case "halo": return new THREE.MeshBasicMaterial({ vertexColors: true, map: makeRadialTexture(), transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false });
  }
}

/** The shared material of a finish (`near`: the floor in view, where glass is seen up close). */
export function finishMaterial(finish: Finish, near = false): THREE.Material {
  const key = `${finish}|${finish === "glass" && near}`;
  let m = cache.get(key);
  if (!m) { m = withXray(make(finish, near)); cache.set(key, m); glassBase.set(m, finish === "glass" ? m.opacity : -1); }
  return m;
}

/** Transparent finishes draw after the opaque ones. */
export const RENDER_ORDER: Partial<Record<Finish, number>> = { glass: 1, halo: 3 };

/** Each cached material's own glass opacity (−1: not glass), so X-Ray can thin the glass and give it back. */
const glassBase = new Map<THREE.Material, number>();
/** At X-Ray 1 the curtain wall, the balustrades and the meeting-room glass keep this much of their opacity. */
export const XRAY_GLASS_KEEP = 0.2;

/** X-Ray (spec R-24): the walls of glass thin out with `u` (0 office … 1 X-Ray). Opacity only: no recompile. */
export function setGlassXray(u: number): void {
  for (const [m, base] of glassBase) if (base >= 0) m.opacity = base * (1 - (1 - XRAY_GLASS_KEEP) * u);
}
