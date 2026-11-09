/**
 * The world outside the glass, always mounted (the intro flies through it; afterwards it is what
 * the office looks out on): Saigon at dusk. A peach-to-violet sky, the river with city lights in the
 * water, parks, dense low-to-mid-rise blocks (podiums with setback towers and rooftop plant rooms,
 * `saigon.cityBlocks`) with a world-space glass facade shader, street lights,
 * the landmarks (SaigonLandmarks), the fictional HQ's lower storeys under the office floor, fog.
 * Moved here from IntroExterior so the office no longer floats in a black void.
 */
import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useThree } from "@react-three/fiber";
import { OFFICE } from "@/engine/presets";
import type { DayLook } from "@/engine/daylight";
import { facadeMaterial, groundMaterial } from "./cityMaterial";
import { cityBlocks, riverDistance, RIVER_HALF_WIDTH, seeded, type Ring } from "./saigon";
import { SaigonLandmarks } from "./SaigonLandmarks";
import { geo, glowMat, standardMat } from "./sceneMaterials";

export const GROUND_Y = -62;
export const TOWER_W = OFFICE.width + 4;
export const TOWER_D = OFFICE.depth + 4;
export const FOG = "#8a6a86";
const LOWER_H = -GROUND_Y - 1;

/** The sky dome's material (exported for scene/life/lifeState.test.ts, which keeps its dusk values equal to engine/daylight.ts). */
export const SKY_MAT = new THREE.ShaderMaterial({
  side: THREE.BackSide,
  depthWrite: false,
  fog: false,
  uniforms: {
    top: { value: new THREE.Color("#1a1c4e") },
    mid: { value: new THREE.Color("#5b4d92") },
    horizon: { value: new THREE.Color("#e6957f") },
    glow: { value: new THREE.Color("#ffb37e") },
    // Time of day (engine/daylight.ts, applySkyLook): strength of the sun-side glow and of the stars; 1 and 1 at dusk.
    glowK: { value: 1 },
    stars: { value: 1 },
  },
  vertexShader: `varying vec3 vPos; void main(){ vPos = position; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
  fragmentShader: `
    uniform vec3 top; uniform vec3 mid; uniform vec3 horizon; uniform vec3 glow; uniform float glowK; uniform float stars; varying vec3 vPos;
    // Arithmetic hash (no sin): sin() of large arguments loses precision on D3D and cut straight seams through the clouds.
    float hash(vec2 p){ vec3 p3 = fract(vec3(p.xyx) * 0.1031); p3 += dot(p3, p3.yzx + 33.33); return fract((p3.x + p3.y) * p3.z); }
    float noise(vec2 p){ vec2 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f);
      return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x), mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), f.x), f.y); }
    float fbm(vec2 p){ float a = 0.5, v = 0.0; for (int i = 0; i < 4; i++) { v += a * noise(p); p = p * 2.03 + vec2(17.0, 9.0); a *= 0.5; } return v; }
    void main(){
      vec3 d = normalize(vPos);
      float h = d.y;
      // Warm tropical dusk. look-2: at dusk the band the windows show (the first few degrees over the horizon) is the glow's
      // own orange, bright at the horizon and deepening to a dark red-orange above it, then violet higher up: a rich sunset
      // gradient, not one flat salmon or mauve wash (owner's bar, tmp/le-hero-r3/01: about (200,97,61) at the horizon,
      // (124,57,47) above it). The band is dusk's own (glowK 1); by day (glowK 0.35 at noon) the horizon is the look's own.
      float dusk = smoothstep(0.5, 1.0, glowK);
      vec3 ember = mix(horizon, glow * vec3(0.62, 0.3, 0.2), dusk);
      vec3 rose = mix(horizon, glow * vec3(0.36, 0.13, 0.11), dusk);
      vec3 c = mix(ember, rose, smoothstep(0.0, 0.035, h));
      c = mix(c, mid, smoothstep(mix(0.05, 0.06, dusk), mix(0.25, 0.22, dusk), h));
      c = mix(c, top, smoothstep(0.3, 0.8, h));
      float toSun = smoothstep(0.2, 1.0, -d.z * 0.5 + 0.5);
      c += glowK * glow * (exp(-pow(h * 11.0, 2.0)) * mix(0.22, 0.04, dusk) + exp(-pow((h - 0.01) * 14.0, 2.0)) * toSun * mix(0.4, 0.08, dusk));
      // Streaky clouds, lit from below by the sunset and fading to violet higher up.
      if (h > -0.02) {
        vec2 uv = d.xz / (h + 0.22) * vec2(1.2, 2.6);
        float cloud = smoothstep(0.44, 0.72, fbm(uv)) * smoothstep(-0.02, 0.1, h) * (1.0 - smoothstep(0.35, 0.7, h));
        vec3 lit = mix(glow * (0.75 + 0.45 * toSun), vec3(0.3, 0.24, 0.42), smoothstep(0.02, 0.32, h));
        c = mix(c, lit, cloud * 0.8);
      }
      // A few pinpoint stars, only where the sky has gone dark.
      vec3 q = floor(d * 300.0);
      c += step(0.9988, fract(sin(dot(q, vec3(12.9, 78.2, 37.7))) * 43758.5)) * smoothstep(0.4, 0.75, h) * 0.5 * stars;
      if (h < -0.05) c = mix(c, vec3(0.015, 0.02, 0.05), smoothstep(-0.05, -0.3, h));
      gl_FragColor = vec4(c, 1.0);
    }`,
});

/** Heights stay well under the HQ (top ≈ 155 m above the office floor) so it reads as the hero. */
const RINGS: { ring: Ring; mat: Parameters<typeof facadeMaterial>[0] }[] = [
  { ring: { count: 900, rMin: 640, rMax: 5200, hMin: 10, hMax: 58, wMin: 22, wMax: 54, seed: 123 }, mat: { cell: [1.8, 3.2], litRatio: 0.26, glow: 1.15, seed: 0.73, base: "#121830", haze: "#8a6a86", airDistance: 2600 } },
  { ring: { count: 110, rMin: 78, rMax: 230, hMin: 12, hMax: 48, wMin: 14, wMax: 30, seed: 11 }, mat: { cell: [1.7, 3.2], litRatio: 0.24, glow: 1.05, seed: 0.31, base: "#10162c", airDistance: 2600 } },
  { ring: { count: 150, rMin: 110, rMax: 330, hMin: 16, hMax: 54, wMin: 12, wMax: 26, seed: 42 }, mat: { cell: [1.7, 3.2], litRatio: 0.26, glow: 1.1, seed: 0.17, base: "#10162c", airDistance: 2600 } },
  { ring: { count: 220, rMin: 300, rMax: 640, hMin: 14, hMax: 56, wMin: 16, wMax: 34, seed: 77 }, mat: { cell: [1.7, 3.2], litRatio: 0.26, glow: 1.05, seed: 0.59, base: "#10162c", haze: "#2c3262", airDistance: 2600 } },
  // A scatter of slender mid-rise towers among the blocks, so the skyline is not one height: still
  // under the HQ and far under the two landmarks, which keep their silhouettes.
  { ring: { count: 70, rMin: 420, rMax: 3600, hMin: 60, hMax: 112, wMin: 13, wMax: 22, seed: 205 }, mat: { cell: [2.2, 3.4], litRatio: 0.4, glow: 1.3, seed: 0.47, base: "#151b36", cool: "#dbe7ff", warm: "#ffd9a6", warmShare: 0.6, airDistance: 2600 } },
];

/** One ring of blocks, setbacks and plant rooms: one instanced draw, the building's character in its instance colour. */
function CityRing({ ring, mat }: { ring: Ring; mat: Parameters<typeof facadeMaterial>[0] }) {
  const ref = useRef<THREE.InstancedMesh>(null);
  const blocks = useMemo(() => cityBlocks(ring, GROUND_Y), [ring]);
  const material = useMemo(() => facadeMaterial({ ...mat, groundY: GROUND_Y, haze: mat?.haze ?? FOG }), [mat]);
  useEffect(() => () => material.dispose(), [material]);
  useLayoutEffect(() => {
    const m = ref.current;
    if (!m) return;
    const mx = new THREE.Matrix4();
    const q = new THREE.Quaternion();
    const up = new THREE.Vector3(0, 1, 0);
    const look = new Float32Array(blocks.length * 3);
    blocks.forEach((b, i) => {
      q.setFromAxisAngle(up, b.rot);
      mx.compose(new THREE.Vector3(b.x, b.y, b.z), q, new THREE.Vector3(b.w, b.h, b.d));
      m.setMatrixAt(i, mx);
      // Read by the facade shader (cityMaterial vInst): style, lit share / 2, kind / 2.
      look.set([b.style, b.lit / 2, b.kind / 2], i * 3);
    });
    // Before the first frame, so the facade program is compiled once, with instance colours.
    m.instanceColor = new THREE.InstancedBufferAttribute(look, 3);
    m.instanceMatrix.needsUpdate = true;
    m.computeBoundingSphere();
  }, [blocks]);
  return <instancedMesh ref={ref} args={[geo.box(1, 1, 1), material, blocks.length]} />;
}

const LIGHTS = 1700;
const STREET_MAT = glowMat("#ffc98a", 1.6);
const STREET_BASE = STREET_MAT.color.clone();

/**
 * Time of day (R-22): the sky's palette and glow, the stars, the fog and the street lights follow the look
 * (engine/daylight.ts); the facades, glass and water follow it through `applyCityLook` (cityMaterial.ts). Only
 * uniforms and colours change. At the dusk look it writes the values these were built with.
 */
export function applySkyLook(scene: THREE.Scene, look: DayLook): void {
  const u = SKY_MAT.uniforms;
  u.top.value.set(look.skyTop);
  u.mid.value.set(look.skyMid);
  u.horizon.value.set(look.skyHorizon);
  u.glow.value.set(look.skyGlow);
  u.glowK.value = look.glowStrength;
  u.stars.value = look.stars;
  if (scene.fog) scene.fog.color.set(look.fog);
  STREET_MAT.color.copy(STREET_BASE).multiplyScalar(look.streetLights);
}

function StreetLights() {
  const ref = useRef<THREE.InstancedMesh>(null);
  useLayoutEffect(() => {
    const m = ref.current;
    if (!m) return;
    const rnd = seeded(9);
    const mx = new THREE.Matrix4();
    // Lights that would fall in the river are dropped; an unwritten instance would sit at the origin,
    // which is the middle of the office floor.
    let placed = 0;
    for (let i = 0; i < LIGHTS; i++) {
      const a = rnd() * Math.PI * 2;
      const r = 60 + Math.sqrt(rnd()) * 3000;
      if (riverDistance(Math.cos(a) * r, Math.sin(a) * r) < RIVER_HALF_WIDTH + 10) continue;
      const s = (0.8 + rnd() * 1.4) * (1 + r / 900);
      mx.makeScale(s, 1, s);
      mx.setPosition(Math.cos(a) * r, GROUND_Y + 0.6, Math.sin(a) * r);
      m.setMatrixAt(placed++, mx);
    }
    m.count = placed;
    m.instanceMatrix.needsUpdate = true;
    m.computeBoundingSphere();
  }, []);
  return <instancedMesh ref={ref} args={[geo.box(1, 0.3, 1), STREET_MAT, LIGHTS]} />;
}

/**
 * The HQ's glass above and below the company's three office floors: darker and more mirror-like
 * than the office band, with fewer windows lit, so the warm office floors are what one reads.
 */
export function towerFacade(): THREE.ShaderMaterial {
  return facadeMaterial({ cell: [1.5, 3.9], litRatio: 0.4, glow: 1.45, base: "#151c38", cool: "#ffe6c4", warm: "#ffd49c", warmShare: 0.75, hero: true, seed: 0.83, groundY: GROUND_Y, hazeHeight: 300, haze: FOG, mirror: 0.85 });
}

/** The HQ below the office floor, plus the terrace ledge and a restrained light line at floor level. */
function TowerBase() {
  const facade = useMemo(() => towerFacade(), []);
  useEffect(() => () => facade.dispose(), [facade]);
  return (
    <group>
      <mesh position={[0, GROUND_Y + LOWER_H / 2, 0]} geometry={geo.box(TOWER_W, LOWER_H, TOWER_D)} material={facade} />
      <mesh receiveShadow position={[0, -0.62, 0]} geometry={geo.box(TOWER_W, 0.5, TOWER_D)} material={standardMat("#232a44", 0.55, 0.3)} />
      {/* Podium / plaza around the base. */}
      <mesh position={[0, GROUND_Y + 1.5, 0]} geometry={geo.box(TOWER_W + 30, 3, TOWER_D + 30)} material={standardMat("#0b1024", 0.8, 0)} />
      <mesh position={[0, GROUND_Y + 3.1, 0]} geometry={geo.box(TOWER_W + 30.4, 0.2, TOWER_D + 30.4)} material={standardMat("#2a2f44", 0.8, 0)} />
    </group>
  );
}

export function WorldBackdrop() {
  const scene = useThree((s) => s.scene);
  const ground = useMemo(() => groundMaterial(GROUND_Y), []);
  useEffect(() => {
    const prev = scene.fog;
    scene.fog = new THREE.Fog(FOG, 750, 9000);
    return () => { scene.fog = prev; ground.dispose(); };
  }, [scene, ground]);
  return (
    <group name="world-backdrop" userData={{ exterior: true }}>
      <mesh geometry={geo.sphere(9500, 32, 16)} material={SKY_MAT} />
      <mesh position={[0, GROUND_Y, 0]} geometry={geo.flatPlane(19000, 19000)} material={ground} />
      <TowerBase />
      <SaigonLandmarks />
      {RINGS.map((r, i) => <CityRing key={i} ring={r.ring} mat={r.mat} />)}
      <StreetLights />
    </group>
  );
}
