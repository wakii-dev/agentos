/**
 * The procedural figure as ONE skinned mesh per person (Stage 6B r2): every part of avatarGeometry.ts
 * is authored in its joint's own frame, so each vertex is bound with full weight to that joint and
 * the skeleton's inverses are identity. The joints are WorkerAvatar's existing groups, posed by
 * avatarRig.ts exactly as before; only the drawing changed, from about seven meshes (seven draw
 * calls, seven more in the shadow pass) to one. Lit parts (visor, chest badge, core) carry their own
 * light in a per-vertex `emit` weight instead of a second, unlit mesh. Two levels of detail share
 * the joints: the far one is swapped in by distance.
 *
 * Opaque at every level (owner 2026-11-07: see-through "ghost" figures looked broken).
 */
import * as THREE from "three";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";
import { KIND_HEX } from "@/ui/labels";
import { avatarGeometry, type AvatarGeometry } from "./avatarGeometry";
import { isHuman, type Person } from "./people";
import { desaturate } from "./sceneMaterials";

/** The joints, in skin-index order. WorkerAvatar binds its groups in this order. */
export const AVATAR_BONES = ["root", "body", "shoulderL", "typingL", "shoulderR", "typingR", "tablet", "head", "headset", "seatedLegs", "hipL", "kneeL", "hipR", "kneeR"] as const;
export type AvatarBone = (typeof AVATAR_BONES)[number];
const BONE = Object.fromEntries(AVATAR_BONES.map((b, i) => [b, i])) as Record<AvatarBone, number>;

/** Further than this from the camera (and not the person in focus), the far level of detail is drawn. */
export const AVATAR_FAR_M = 13;

/** Bind a part to one joint with full weight, keeping only what every part has (position, normal, colour). */
function bound(g: THREE.BufferGeometry, bone: AvatarBone, emit = 0): THREE.BufferGeometry | null {
  const count = g.getAttribute("position")?.count ?? 0;
  if (count === 0) return null;
  const out = new THREE.BufferGeometry();
  for (const k of ["position", "normal", "color"]) out.setAttribute(k, g.getAttribute(k));
  if (g.index) out.setIndex(g.index);
  const idx = new Uint16Array(count * 4);
  const wgt = new Float32Array(count * 4);
  for (let i = 0; i < count; i++) { idx[i * 4] = BONE[bone]; wgt[i * 4] = 1; }
  out.setAttribute("skinIndex", new THREE.BufferAttribute(idx, 4));
  out.setAttribute("skinWeight", new THREE.BufferAttribute(wgt, 4));
  out.setAttribute("emit", new THREE.BufferAttribute(new Float32Array(count).fill(emit), 1));
  return out;
}

function join(p: AvatarGeometry): THREE.BufferGeometry {
  const parts = [
    bound(p.body, "body"), bound(p.glow, "body", 1),
    bound(p.shoulderL, "shoulderL"), bound(p.foreL, "typingL"),
    bound(p.shoulderR, "shoulderR"), bound(p.foreR, "typingR"), bound(p.tablet, "tablet"),
    bound(p.head, "head"), bound(p.visor, "head", 1), bound(p.headset, "headset"),
    bound(p.legs, "seatedLegs"),
    bound(p.thigh, "hipL"), bound(p.shin, "kneeL"), bound(p.thigh, "hipR"), bound(p.shin, "kneeR"),
  ].filter((g): g is THREE.BufferGeometry => g !== null);
  const merged = mergeGeometries(parts);
  if (!merged) throw new Error("avatarSkin: the figure's parts could not be joined");
  return merged;
}

export interface AvatarSkin { near: THREE.BufferGeometry; far: THREE.BufferGeometry }
const skins = new Map<string, AvatarSkin>();

export function avatarSkin(person: Person, offline: boolean): AvatarSkin {
  const key = `${person.id}|${offline ? 1 : 0}`;
  let hit = skins.get(key);
  if (!hit) {
    hit = { near: join(avatarGeometry(person, offline)), far: join(avatarGeometry(person, offline, true)) };
    skins.set(key, hit);
  }
  return hit;
}

/**
 * The light every figure gets from the viewer's side (as the rigged figures do, figureShader.ts), so
 * a person against the dusk glazing keeps a face and a crisp edge; the lit parts' own light; and, for
 * a digital worker, a thin rim in its kind's colour.
 */
function figureMaterial(rim: THREE.Color | null, key: string): THREE.MeshStandardMaterial {
  const m = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: rim ? 0.42 : 0.62, metalness: rim ? 0.18 : 0, envMapIntensity: rim ? 0.75 : 0.9, transparent: false, opacity: 1 });
  m.onBeforeCompile = (shader) => {
    shader.uniforms.uRim = { value: rim ?? new THREE.Color(0, 0, 0) };
    shader.vertexShader = `attribute float emit;\nvarying float vEmit;\n${shader.vertexShader}`.replace("#include <begin_vertex>", "#include <begin_vertex>\n  vEmit = emit;");
    shader.fragmentShader = `uniform vec3 uRim;\nvarying float vEmit;\n${shader.fragmentShader}`.replace(
      "#include <emissivemap_fragment>",
      `#include <emissivemap_fragment>
  {
    float facing = max(dot(normal, normalize(vViewPosition)), 0.0);
    totalEmissiveRadiance += diffuseColor.rgb * 0.2 * facing;
    totalEmissiveRadiance += vColor.rgb * vEmit * 1.6;
    totalEmissiveRadiance += uRim * (0.02 + 0.42 * pow(1.0 - facing, 2.8)) * (1.0 - vEmit);
  }`,
    );
  };
  m.customProgramCacheKey = () => `avatar-skin-${rim ? "rim" : "plain"}`;
  m.name = key;
  return m;
}

/** Shared by every person: all colour lives in the vertices. Solid, matte: a human body. */
export const AVATAR_MAT = figureMaterial(null, "avatar-human");

const rimMats = new Map<string, THREE.MeshStandardMaterial>();
/** A digital worker's: solid, satin, a rim in the kind's colour. One per colour. */
export function digitalMaterial(hex: string): THREE.MeshStandardMaterial {
  let m = rimMats.get(hex);
  if (!m) { m = figureMaterial(new THREE.Color(hex), `avatar-digital-${hex}`); rimMats.set(hex, m); }
  return m;
}
export const AVATAR_HOLO_MAT = digitalMaterial(KIND_HEX.ai);

export function avatarMaterial(person: Person, offline: boolean): THREE.MeshStandardMaterial {
  if (isHuman(person)) return AVATAR_MAT;
  return digitalMaterial(offline ? desaturate(KIND_HEX[person.kind]) : KIND_HEX[person.kind]);
}
