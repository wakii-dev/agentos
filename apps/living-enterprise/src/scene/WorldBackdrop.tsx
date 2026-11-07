/**
 * The world outside the glass, always mounted (the intro flies through it; afterwards it is what
 * the office looks out on): Saigon at dusk. A peach-to-violet sky, the river with city lights in the
 * water, parks, dense low-to-mid-rise blocks with a world-space glass facade shader, street lights,
 * the landmarks (SaigonLandmarks), the fictional HQ's lower storeys under the office floor, fog.
 * Moved here from IntroExterior so the office no longer floats in a black void.
 */
import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useThree } from "@react-three/fiber";
import { OFFICE } from "@/engine/presets";
import { facadeMaterial, groundMaterial } from "./cityMaterial";
import { riverDistance, RIVER_HALF_WIDTH } from "./saigon";
import { SaigonLandmarks } from "./SaigonLandmarks";
import { geo, glowMat, standardMat } from "./sceneMaterials";

export const GROUND_Y = -62;
export const TOWER_W = OFFICE.width + 4;
export const TOWER_D = OFFICE.depth + 4;
export const FOG = "#8a6a86";
const LOWER_H = -GROUND_Y - 1;

const SKY_MAT = new THREE.ShaderMaterial({
  side: THREE.BackSide,
  depthWrite: false,
  fog: false,
  uniforms: {
    top: { value: new THREE.Color("#1a1c4e") },
    mid: { value: new THREE.Color("#5b4d92") },
    horizon: { value: new THREE.Color("#e6957f") },
    glow: { value: new THREE.Color("#ffb37e") },
  },
  vertexShader: `varying vec3 vPos; void main(){ vPos = position; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
  fragmentShader: `
    uniform vec3 top; uniform vec3 mid; uniform vec3 horizon; uniform vec3 glow; varying vec3 vPos;
    float hash(vec2 p){ return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
    float noise(vec2 p){ vec2 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f);
      return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x), mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), f.x), f.y); }
    float fbm(vec2 p){ float a = 0.5, v = 0.0; for (int i = 0; i < 4; i++) { v += a * noise(p); p = p * 2.03 + vec2(17.0, 9.0); a *= 0.5; } return v; }
    void main(){
      vec3 d = normalize(vPos);
      float h = d.y;
      // Peach at the horizon, through rose, to violet overhead: warm tropical dusk.
      vec3 c = mix(horizon, mid, smoothstep(0.0, 0.2, h));
      c = mix(c, top, smoothstep(0.2, 0.75, h));
      float toSun = smoothstep(0.2, 1.0, -d.z * 0.5 + 0.5);
      c += glow * (exp(-pow(h * 11.0, 2.0)) * 0.22 + exp(-pow((h - 0.02) * 16.0, 2.0)) * toSun * 0.4);
      // Streaky clouds, lit from below by the sunset and fading to violet higher up.
      if (h > -0.02) {
        vec2 uv = d.xz / (h + 0.22) * vec2(1.2, 2.6);
        float cloud = smoothstep(0.44, 0.72, fbm(uv)) * smoothstep(-0.02, 0.1, h) * (1.0 - smoothstep(0.35, 0.7, h));
        vec3 lit = mix(glow * (0.75 + 0.45 * toSun), vec3(0.3, 0.24, 0.42), smoothstep(0.02, 0.32, h));
        c = mix(c, lit, cloud * 0.8);
      }
      // A few pinpoint stars, only where the sky has gone dark.
      vec3 q = floor(d * 300.0);
      c += step(0.9988, fract(sin(dot(q, vec3(12.9, 78.2, 37.7))) * 43758.5)) * smoothstep(0.4, 0.75, h) * 0.5;
      if (h < -0.05) c = mix(c, vec3(0.015, 0.02, 0.05), smoothstep(-0.05, -0.3, h));
      gl_FragColor = vec4(c, 1.0);
    }`,
});

function seeded(seed: number) {
  let s = seed >>> 0;
  return () => { s = (s + 0x6d2b79f5) >>> 0; let t = Math.imul(s ^ (s >>> 15), 1 | s); t ^= t + Math.imul(t ^ (t >>> 7), 61 | t); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}

interface Ring { count: number; rMin: number; rMax: number; hMin: number; hMax: number; wMin: number; wMax: number; seed: number }

/** Heights stay well under the HQ (top ≈ 155 m above the office floor) so it reads as the hero. */
const RINGS: { ring: Ring; mat: Parameters<typeof facadeMaterial>[0] }[] = [
  { ring: { count: 900, rMin: 640, rMax: 5200, hMin: 10, hMax: 58, wMin: 22, wMax: 54, seed: 123 }, mat: { cell: [1.8, 3.2], litRatio: 0.26, glow: 1.15, seed: 0.73, base: "#121830", haze: "#8a6a86" } },
  { ring: { count: 110, rMin: 78, rMax: 230, hMin: 12, hMax: 48, wMin: 14, wMax: 30, seed: 11 }, mat: { cell: [1.7, 3.2], litRatio: 0.24, glow: 1.05, seed: 0.31, base: "#10162c" } },
  { ring: { count: 150, rMin: 110, rMax: 330, hMin: 16, hMax: 54, wMin: 12, wMax: 26, seed: 42 }, mat: { cell: [1.7, 3.2], litRatio: 0.26, glow: 1.1, seed: 0.17, base: "#10162c" } },
  { ring: { count: 220, rMin: 300, rMax: 640, hMin: 14, hMax: 56, wMin: 16, wMax: 34, seed: 77 }, mat: { cell: [1.7, 3.2], litRatio: 0.26, glow: 1.05, seed: 0.59, base: "#10162c", haze: "#2c3262" } },
  // A scatter of slender mid-rise towers among the blocks, so the skyline is not one height: still
  // under the HQ and far under the two landmarks, which keep their silhouettes.
  { ring: { count: 70, rMin: 420, rMax: 3600, hMin: 60, hMax: 112, wMin: 13, wMax: 22, seed: 205 }, mat: { cell: [2.2, 3.4], litRatio: 0.4, glow: 1.3, seed: 0.47, base: "#151b36", cool: "#dbe7ff", warm: "#ffd9a6", warmShare: 0.6 } },
];

function CityRing({ ring, mat }: { ring: Ring; mat: Parameters<typeof facadeMaterial>[0] }) {
  const ref = useRef<THREE.InstancedMesh>(null);
  const material = useMemo(() => facadeMaterial({ ...mat, groundY: GROUND_Y, haze: mat?.haze ?? FOG }), [mat]);
  useEffect(() => () => material.dispose(), [material]);
  useLayoutEffect(() => {
    const m = ref.current;
    if (!m) return;
    const rnd = seeded(ring.seed);
    const mx = new THREE.Matrix4();
    const q = new THREE.Quaternion();
    const up = new THREE.Vector3(0, 1, 0);
    for (let i = 0; i < ring.count; i++) {
      // Nothing is built in the river: try again until the block lands on a bank.
      let a = rnd() * Math.PI * 2;
      let r = ring.rMin + Math.sqrt(rnd()) * (ring.rMax - ring.rMin);
      for (let tries = 0; tries < 12 && riverDistance(Math.cos(a) * r, Math.sin(a) * r) < RIVER_HALF_WIDTH + 45; tries++) {
        a = rnd() * Math.PI * 2;
        r = ring.rMin + Math.sqrt(rnd()) * (ring.rMax - ring.rMin);
      }
      const w = ring.wMin + rnd() * (ring.wMax - ring.wMin);
      const d = ring.wMin + rnd() * (ring.wMax - ring.wMin);
      const h = ring.hMin + rnd() * rnd() * (ring.hMax - ring.hMin);
      // Blocks are mostly grid-aligned (city plan), a few rotated a little.
      q.setFromAxisAngle(up, rnd() < 0.8 ? 0 : rnd() * 0.5 - 0.25);
      mx.compose(new THREE.Vector3(Math.cos(a) * r, GROUND_Y + h / 2, Math.sin(a) * r), q, new THREE.Vector3(w, h, d));
      m.setMatrixAt(i, mx);
    }
    m.instanceMatrix.needsUpdate = true;
    m.computeBoundingSphere();
  }, [ring]);
  return <instancedMesh ref={ref} args={[geo.box(1, 1, 1), material, ring.count]} />;
}

const LIGHTS = 1700;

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
  return <instancedMesh ref={ref} args={[geo.box(1, 0.3, 1), glowMat("#ffc98a", 1.6), LIGHTS]} />;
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
    <group name="world-backdrop">
      <mesh geometry={geo.sphere(9500, 32, 16)} material={SKY_MAT} />
      <mesh position={[0, GROUND_Y, 0]} geometry={geo.flatPlane(19000, 19000)} material={ground} />
      <TowerBase />
      <SaigonLandmarks />
      {RINGS.map((r, i) => <CityRing key={i} ring={r.ring} mat={r.mat} />)}
      <StreetLights />
    </group>
  );
}
