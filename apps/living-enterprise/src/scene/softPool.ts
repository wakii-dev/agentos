/**
 * A soft pool of light on the floor at someone's feet (owner 2026-11-08: the thin rings under people's feet flashed and
 * broke up, 3 to 6 cm wide on the floor and sub-pixel at a grazing angle). It replaces every ring that marked a person:
 *
 *   the person the camera follows   a pool of POOL_STRENGTH.follow
 *   hovered or selected             the same pool, dimmer (POOL_STRENGTH.focus)
 *   anyone else                     nothing: status and role are on the uniform's LEDs and the DW badge
 *
 * A radial gradient that fades to nothing (`poolProfile`: zero value AND zero slope at the rim), so it has no edge and
 * no line for a pixel row to catch. It fades in over POOL_FADE_S on an ease-in-out curve, then holds steady: no pulse,
 * nothing that repeats. The same fade when it goes, and when a person changes role (focus → follow) the strength eases.
 * The fade runs with reduced motion too: it is a change of light, never motion, and nothing about it repeats.
 *
 * Pure rules here, the layer in FollowMarker.tsx (one instanced draw per floor drawn in full, none while no pool shows).
 */
import * as THREE from "three";
import { easeLight } from "./life/calmLight";

export type PoolRole = "follow" | "focus";

/** Additive light at the centre of the pool, in a neutral warm white: never a status's or a kind's colour. */
/** final-look review ("a white floor hotspot" round the followed worker, over the bloom threshold on the lit stone): 0.7 → 0.45. */
export const POOL_STRENGTH: Readonly<Record<PoolRole, number>> = { follow: 0.45, focus: 0.3 };
export const POOL_HEX = "#fff1de";
/** Radius on the floor, metres: well past a seated person's chair and desk edge, so it reads as light round them. */
export const POOL_RADIUS_M = 1.35;
/** Seconds for a pool to fade fully in, or out. */
export const POOL_FADE_S = 0.6;
/** Above the rugs (1.6 cm) and their rims (3 cm). */
export const POOL_Y_M = 0.036;
/** Pools drawn at once at most: the followed person, the selected and the hovered one, and one still fading out. */
export const MAX_POOLS = 4;

/** Who has a pool this frame and how strong: follow wins over focus. Pure. */
export function poolGoals(s: { selectedWorkerId: string | null; hoveredWorkerId: string | null }, followed: string | null): Map<string, PoolRole> {
  const out = new Map<string, PoolRole>();
  for (const id of [s.selectedWorkerId, s.hoveredWorkerId]) if (id) out.set(id, "focus");
  if (followed) out.set(followed, "follow");
  return out;
}

export interface PoolEntry {
  id: string;
  /** 0 … 1: how far through its fade it is (linear in time). */
  fade: number;
  /** The light at the centre, eased toward its role's. */
  strength: number;
  role: PoolRole | null;
}

/**
 * The pools one frame on: each wanted person's pool fades in (a new one starts at its role's strength, so only the
 * fade moves), an unwanted one fades out and is dropped once dark. Mutates and returns `entries`. Pure of the clock.
 */
export function stepPools(entries: PoolEntry[], goals: ReadonlyMap<string, PoolRole>, dtS: number): PoolEntry[] {
  const dt = Math.min(0.25, Math.max(0, dtS));
  for (const [id, role] of goals) if (!entries.some((e) => e.id === id)) entries.push({ id, fade: 0, strength: POOL_STRENGTH[role], role });
  for (const e of entries) {
    e.role = goals.get(e.id) ?? null;
    e.fade = Math.min(1, Math.max(0, e.fade + (e.role ? 1 : -1) * (dt / POOL_FADE_S)));
    if (e.role) e.strength = easeLight(e.strength, POOL_STRENGTH[e.role], dt, false);
  }
  for (let i = entries.length - 1; i >= 0; i--) if (!entries[i].role && entries[i].fade <= 0) entries.splice(i, 1);
  // The newest wanted pools first; anything over the cap (a burst of hovering) is the oldest one fading out.
  entries.sort((a, b) => Number(!!b.role) - Number(!!a.role));
  if (entries.length > MAX_POOLS) entries.length = MAX_POOLS;
  return entries;
}

/** Ease-in-out of a linear fade: the pool starts and settles with no visible step. */
export function poolLevel(e: Pick<PoolEntry, "fade" | "strength">): number {
  const f = e.fade;
  return e.strength * f * f * (3 - 2 * f);
}

/**
 * The pool's light at `r`, a share of its radius: 1 at the centre, 0 with a flat slope at the rim and beyond. Broad in
 * the middle (half its light at 0.54 of the radius), so it shows round a seated person's chair and not only under it.
 */
export function poolProfile(r: number): number {
  const q = 1 - Math.min(1, r * r);
  return q * q;
}

const POOL_GLSL = /* glsl */ `
  float q = 1.0 - min(1.0, dot(vPool, vPool));
  float light = q * q;
`;

let material: THREE.ShaderMaterial | null = null;
/**
 * The one pool material: additive, depth-tested (a desk or a chair stands in front of it), never writes depth. Per
 * instance `iLight`, the level (`poolLevel`); the colour is POOL_HEX. Same profile as `poolProfile`.
 */
export function poolMaterial(): THREE.ShaderMaterial {
  if (material) return material;
  material = new THREE.ShaderMaterial({
    name: "soft-pool",
    uniforms: { uColor: { value: new THREE.Color(POOL_HEX) } },
    vertexShader: /* glsl */ `
      attribute float iLight;
      varying vec2 vPool;
      varying float vLight;
      void main() {
        vPool = position.xy / ${POOL_RADIUS_M.toFixed(4)};
        vLight = iLight;
        gl_Position = projectionMatrix * modelViewMatrix * instanceMatrix * vec4(position, 1.0);
      }`,
    fragmentShader: /* glsl */ `
      uniform vec3 uColor;
      varying vec2 vPool;
      varying float vLight;
      void main() {
        ${POOL_GLSL}
        gl_FragColor = vec4(uColor * (light * vLight), 1.0);
      }`,
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    toneMapped: false,
  });
  return material;
}

/** A flat disc's square, lying on the floor (the plane's xy is the floor's xz once the instance turns it). */
export function poolGeometry(count: number): THREE.BufferGeometry {
  const g = new THREE.PlaneGeometry(POOL_RADIUS_M * 2, POOL_RADIUS_M * 2);
  g.setAttribute("iLight", new THREE.InstancedBufferAttribute(new Float32Array(Math.max(1, count)), 1).setUsage(THREE.DynamicDrawUsage));
  return g;
}
