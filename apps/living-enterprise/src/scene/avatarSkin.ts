/**
 * The procedural figure as ONE skinned mesh per person (Stage 6B r2): every part of avatarGeometry.ts
 * is authored in its joint's own frame, so each vertex is bound with full weight to that joint and
 * the skeleton's inverses are identity. The joints are WorkerAvatar's existing groups, posed by
 * avatarRig.ts exactly as before; only the drawing changed, from about seven meshes (seven draw
 * calls, seven more in the shadow pass) to one. Two levels of detail share the joints: the far one is
 * swapped in by distance.
 *
 * A digital worker carries its status LEDs here too, in the simpler form this path can afford (`figureMaterial`).
 * Its clothes and head come from avatarGeometry.ts. Opaque at every level (owner 2026-11-07: see-through
 * "ghost" figures looked broken).
 */
import * as THREE from "three";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";
import { avatarGeometry, type AvatarGeometry } from "./avatarGeometry";
import { LED_GLSL, LED_SHARED, ledUniforms, type LedUniforms } from "./figureShaderLed";
import { isHuman, type Person } from "./people";

/** The joints, in skin-index order. WorkerAvatar binds its groups in this order. */
export const AVATAR_BONES = ["root", "body", "shoulderL", "typingL", "shoulderR", "typingR", "tablet", "head", "headset", "seatedLegs", "hipL", "kneeL", "hipR", "kneeR"] as const;
export type AvatarBone = (typeof AVATAR_BONES)[number];
const BONE = Object.fromEntries(AVATAR_BONES.map((b, i) => [b, i])) as Record<AvatarBone, number>;

/** Further than this from the camera (and not the person in focus), the far level of detail is drawn. */
export const AVATAR_FAR_M = 13;

/** Bind a part to one joint with full weight, keeping only what every part has (position, normal, colour). */
function bound(g: THREE.BufferGeometry, bone: AvatarBone): THREE.BufferGeometry | null {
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
  return out;
}

/** The figure's parts on their joints. */
function join(p: AvatarGeometry): THREE.BufferGeometry {
  const parts = [
    bound(p.body, "body"),
    bound(p.shoulderL, "shoulderL"), bound(p.foreL, "typingL"),
    bound(p.shoulderR, "shoulderR"), bound(p.foreR, "typingR"), bound(p.tablet, "tablet"),
    bound(p.head, "head"), bound(p.headset, "headset"),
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
 * a person against the dusk glazing keeps a face and a crisp edge; and, for a digital worker, its status
 * LEDs in this figure's simpler form: a strip on the collar, a line down the outer side of each upper arm
 * (softly lit at rest, at full while executing a task), a bar for the chest logo and a line down the back, in the colour and with
 * the intensity of its status (figureShaderLed.ts). Each LED is placed in its own joint's frame (every
 * part is authored in it, avatarGeometry.ts), so it moves with the figure. No rim, no lit parts.
 */
function figureMaterial(led: LedUniforms | null, key: string): THREE.MeshStandardMaterial {
  const m = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: led ? 0.55 : 0.62, metalness: 0, envMapIntensity: led ? 0.8 : 0.9, transparent: false, opacity: 1 });
  m.onBeforeCompile = (shader) => {
    if (led) Object.assign(shader.uniforms, led, LED_SHARED);
    shader.vertexShader = `varying vec3 vLedPos;\nvarying float vLedJoint;\n${shader.vertexShader}`.replace("#include <begin_vertex>", "#include <begin_vertex>\n  vLedPos = position;\n  vLedJoint = skinIndex.x;");
    shader.fragmentShader = `varying vec3 vLedPos;\nvarying float vLedJoint;\n${led ? FALLBACK_LED : ""}\n${shader.fragmentShader}`.replace(
      "#include <emissivemap_fragment>",
      `#include <emissivemap_fragment>
  totalEmissiveRadiance += diffuseColor.rgb * 0.2 * max(dot(normal, normalize(vViewPosition)), 0.0);
  ${led ? "totalEmissiveRadiance += fallbackLed(vViewPosition.z);" : ""}`,
    );
  };
  m.customProgramCacheKey = () => `avatar-skin-${led ? "dw-4" : "plain-2"}`;
  m.name = key;
  return m;
}

/** The fallback's LEDs, in joint space: body (1), upper arms (2 left, 4 right). Landmarks from avatarGeometry.ts. */
const FALLBACK_LED = /* glsl */ `
${LED_GLSL}
float onJoint(float j) { return 1.0 - step(0.5, abs(vLedJoint - j)); }
float band(float v, float a, float b) { return step(a, v) * step(v, b); }
vec3 fallbackLed(float depth) {
  vec3 q = vLedPos;
  float px = screenPx(depth);
  float far = ledFar(px);
  float body = onJoint(1.0);
  float collar = body * step(0.02, q.z) * band(abs(q.x), 0.012, 0.05) * ledLine(q.y - 1.112, 0.004, px, 0.012);
  float back = body * step(q.z, -0.03) * band(q.y, 0.62, 1.09) * ledLine(q.x, 0.003, px, 0.014);
  float logo = body * step(0.05, q.z) * band(q.x, 0.06, 0.11) * ledLine(q.y - 0.985, 0.004, px, 0.01);
  float side = onJoint(4.0) - onJoint(2.0);
  float arm = abs(side) * smoothstep(0.034, 0.042, side * q.x) * step(q.y, -0.02);
  float light = collar * ledGain(abs(q.x), far) + back * ledGain(1.09 - q.y, far) + logo * ledGlow() + arm * uLed.z * ledGain(0.1 - q.y, far);
  return uLedColor * ledBright(uLed.y * light, far);
}
`;

/** Shared by every person: all colour lives in the vertices. Solid, matte: a human body. */
export const AVATAR_MAT = figureMaterial(null, "avatar-human");

const dwMats = new Map<string, THREE.MeshStandardMaterial>();
/** A digital worker's: solid, with its own LED uniforms (WorkerAvatar sets them from its state, `avatarLed`). One per worker. */
export function avatarMaterial(person: Person, offline: boolean): THREE.MeshStandardMaterial {
  if (isHuman(person)) return AVATAR_MAT;
  const key = `${person.id}|${offline ? 1 : 0}`;
  let m = dwMats.get(key);
  if (!m) {
    const led = ledUniforms();
    m = figureMaterial(led, `avatar-dw-${key}`);
    m.userData.led = led;
    dwMats.set(key, m);
  }
  return m;
}

/** The LED uniforms of a figure's material; null on a person's. */
export function avatarLed(m: THREE.MeshStandardMaterial): LedUniforms | null {
  return (m.userData.led as LedUniforms | undefined) ?? null;
}
