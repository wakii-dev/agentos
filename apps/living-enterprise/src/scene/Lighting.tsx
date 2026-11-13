/**
 * Lighting rig (Stage 6B r2, "photoreal but light"): ONE warm, low sunset sun as the key (the only
 * realtime shadow), a cool sky fill, a soft front fill for faces, and the room's ambient light and
 * reflections from a PROCEDURAL environment built from Lightformers (warm sun-side strip, cool sky dome,
 * soft ceiling panels; no HDR file, no network; its strength `ENV` below). No per-fixture realtime lights: the ceiling's light strips are emissive
 * (building/Ceiling.tsx) and the ceiling panels live in the environment, so every fragment pays for
 * three lights, not seven.
 *
 * The rig follows the floor in focus (`useFloorView().focus`, the same rule the building draws by):
 * the sun's shadow camera is fitted tightly around that storey, in the light's own space, so the
 * shadow map's texels land on the floor one looks at. With the whole tower in view (section, intro)
 * it frames the whole tower.
 *
 * Converge-and-freeze: the sun's shadow map re-renders only while a shadow caster moves (or the
 * rig changes); once every caster has held still for a few checks the map is frozen and the shadow
 * pass costs nothing. Moving people keep it live, so it never shows a stale shadow.
 */
import { useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { Environment, Lightformer } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { useStore } from "@/engine/store";
import { BUILDING_HEIGHT, FLOOR_HEIGHT, floorY, type FloorIndex } from "@/engine/levels";
import { OFFICE } from "@/engine/presets";
import { useFloorView } from "./building/floorView";
import { LIFE } from "./life/lifeState";

/** Towards the sun: low (â‰ˆ18Â°) over the back facade, where the sky shader's sunset glow is (âˆ’z). */
export const SUN_DIR = new THREE.Vector3(26, 13, -30).normalize();
const SUN_DISTANCE = 60;
const SHADOW_MARGIN = 1;

export interface Box3Like { min: [number, number, number]; max: [number, number, number] }

/** What the sun's shadow must cover: the storey in focus (slab above included), or the whole tower. */
export function shadowBox(focus: FloorIndex | null): Box3Like {
  const hx = OFFICE.width / 2 + SHADOW_MARGIN;
  const hz = OFFICE.depth / 2 + SHADOW_MARGIN;
  const y0 = focus === null ? 0 : floorY(focus);
  const y1 = focus === null ? BUILDING_HEIGHT : y0 + FLOOR_HEIGHT;
  return { min: [-hx, y0 - 0.2, -hz], max: [hx, y1 + 0.2, hz] };
}

export interface ShadowFit {
  position: THREE.Vector3;
  target: THREE.Vector3;
  left: number; right: number; top: number; bottom: number; near: number; far: number;
}

/** The tightest orthographic shadow frustum around `box` for a sun shining from `dir`. Pure. */
export function fitShadow(dir: THREE.Vector3, box: Box3Like, distance = SUN_DISTANCE): ShadowFit {
  const target = new THREE.Vector3((box.min[0] + box.max[0]) / 2, (box.min[1] + box.max[1]) / 2, (box.min[2] + box.max[2]) / 2);
  const position = target.clone().addScaledVector(dir, distance);
  const view = new THREE.Matrix4().lookAt(position, target, new THREE.Vector3(0, 1, 0)).setPosition(position).invert();
  const lo = new THREE.Vector3(Infinity, Infinity, Infinity);
  const hi = new THREE.Vector3(-Infinity, -Infinity, -Infinity);
  const p = new THREE.Vector3();
  for (let i = 0; i < 8; i++) {
    p.set(i & 1 ? box.max[0] : box.min[0], i & 2 ? box.max[1] : box.min[1], i & 4 ? box.max[2] : box.min[2]).applyMatrix4(view);
    lo.min(p);
    hi.max(p);
  }
  // Camera space looks down âˆ’z: near/far are the negated z range.
  return { position, target, left: lo.x, right: hi.x, bottom: lo.y, top: hi.y, near: Math.max(0.1, -hi.z - 1), far: -lo.z + 1 };
}

/**
 * three 0.18x's soft shadows (PCF) take 5 taps on a disc that is rotated per pixel by interleaved
 * gradient noise, meant to be averaged away by temporal AA. This app has no TAA, so every penumbra on
 * the floor showed the noise as a fine dither (Gate 6B blind review). Same cost class, no noise:
 * 4 fixed taps on a rotated grid, each a hardware 2x2 depth compare, spaced under one texel apart so
 * the ramps join into one smooth penumbra about `2 * radius` texels wide. Point lights are untouched.
 */
const NOISY_PCF = /float phi = interleavedGradientNoise\( gl_FragCoord\.xy \) \* PI2;\s*shadow = \([\s\S]*?\) \* 0\.2;/;
const SMOOTH_PCF = /* glsl */ `vec2 k = radius * 0.5;
				shadow = (
					texture( shadowMap, vec3( shadowCoord.xy + vec2( 0.25, 0.75 ) * k, shadowCoord.z ) ) +
					texture( shadowMap, vec3( shadowCoord.xy + vec2( 0.75, -0.25 ) * k, shadowCoord.z ) ) +
					texture( shadowMap, vec3( shadowCoord.xy + vec2( -0.25, -0.75 ) * k, shadowCoord.z ) ) +
					texture( shadowMap, vec3( shadowCoord.xy + vec2( -0.75, 0.25 ) * k, shadowCoord.z ) )
				) * 0.25; // le:smooth-pcf`;

/** The shadow chunk with the noise-free PCF; unchanged (and the e2e/unit check fails) if three's chunk no longer matches. */
export function smoothShadowChunk(src: string): string {
  return src.replace(NOISY_PCF, SMOOTH_PCF);
}

/** three's own shadow chunk, as shipped (kept for the unit check). */
export const THREE_SHADOW_CHUNK = THREE.ShaderChunk.shadowmap_pars_fragment;
// Before any material compiles (Office3D imports this module): every program, on every tier, gets the same chunk.
THREE.ShaderChunk.shadowmap_pars_fragment = smoothShadowChunk(THREE_SHADOW_CHUNK);

/** Penumbra width of the sun's shadow, in shadow-map texels (half of it; see SMOOTH_PCF). */
export const SUN_SHADOW_RADIUS = 3;

/** Freeze once the casters' signature has not changed for this many checks in a row. */
export const STABLE_CHECKS = 3;
const CHECK_EVERY = 12;

export interface FreezeState { signature: number; stable: number; frozen: boolean }

/** Converge-and-freeze, pure: any change (a caster moved, the rig changed) un-freezes at once. */
export function nextFreeze(s: FreezeState, signature: number): FreezeState {
  // Written as "not within tolerance" so the NaN of a fresh state counts as a change.
  if (!(Math.abs(signature - s.signature) <= 1e-6 * Math.max(1, Math.abs(signature)))) return { signature, stable: 0, frozen: false };
  const stable = s.stable + 1;
  return { signature, stable, frozen: stable >= STABLE_CHECKS };
}

const _e = new THREE.Matrix4();
/** One number that changes when any visible shadow caster moves, animates, appears or hides. */
export function casterSignature(root: THREE.Object3D): number {
  let sig = 0;
  let n = 0;
  root.traverseVisible((o) => {
    const m = o as THREE.Mesh;
    if (!m.isMesh || !o.castShadow) return;
    n++;
    const e = o.matrixWorld.elements;
    sig += n * (e[12] * 1.3 + e[13] * 1.7 + e[14] * 1.9 + e[0] + e[2] * 0.7 + e[8] * 0.3);
    const inst = o as THREE.InstancedMesh;
    if (inst.isInstancedMesh) sig += n * (inst.instanceMatrix.version * 7 + inst.count * 3);
    const sk = o as THREE.SkinnedMesh;
    if (sk.isSkinnedMesh) for (const b of sk.skeleton.bones) { _e.copy(b.matrixWorld); sig += _e.elements[12] + _e.elements[13] * 1.1 + _e.elements[14] * 1.2 + _e.elements[0] * 0.5 + _e.elements[4] * 0.3; }
  });
  return sig + n * 1e3;
}

declare global {
  interface Window {
    /** Dev-only: is the sun's shadow map frozen, and where is its shadow box (look e2e, probes). */
    __livingEnterpriseSun?: () => { frozen: boolean; focus: FloorIndex | null; targetY: number };
  }
}

/** Soft ceiling panels for the environment: what glossy desks, screens and the stone floor reflect. */
const PANELS: [number, number][] = [[-12, -8], [0, -8], [12, -8], [-12, 4], [0, 4], [12, 4]];

/**
 * The environment's content (look-2, art-director review: the overview read dark and muddy, desks and chairs crushed to
 * black). The environment is the room's ambient light as well as its reflections: an office lit by its ceiling reads by
 * it, under the one sun. Measured on the default view at 1440x900 (median L* of the stage, the owner's bar 41.5): 23.6
 * with the panels at 5, 32 with every source doubled, 39 tripled (flat and pastel, the column shadows gone); at 1.75x the
 * desks read and the shade side keeps its depth. Its strength on screen stays `RIG.env` (the time of day scales it).
 */
const ENV_GAIN = 1.5;
export const ENV = {
  dome: new THREE.Color("#585e7a").multiplyScalar(ENV_GAIN),
  sunset: 3.4 * ENV_GAIN,
  sun: 9 * ENV_GAIN,
  panels: 5 * ENV_GAIN,
  bounce: 1.1 * ENV_GAIN,
} as const;

/** Light levels: key (sun) against the fills, which set how deep the shade side of the room goes. */
export const RIG = { sun: 3.2, hemi: 0.24, front: 0.45, env: 0.42 } as const;

export function Lighting() {
  const quality = useStore((s) => s.quality);
  const focus = useFloorView().focus;
  const sun = useRef<THREE.DirectionalLight>(null);
  const hemi = useRef<THREE.HemisphereLight>(null);
  const front = useRef<THREE.DirectionalLight>(null);
  const applied = useRef(-1);
  const mapSize = quality === "low" ? 1024 : 2048;
  const fit = useMemo(() => fitShadow(SUN_DIR, shadowBox(focus)), [focus]);
  const freeze = useRef<FreezeState>({ signature: NaN, stable: 0, frozen: false });
  const frame = useRef(0);

  // Shadow camera bounds are set imperatively: three only re-reads them after updateProjectionMatrix().
  useLayoutEffect(() => {
    const light = sun.current;
    if (!light) return;
    const cam = light.shadow.camera;
    Object.assign(cam, { left: fit.left, right: fit.right, top: fit.top, bottom: fit.bottom, near: fit.near, far: fit.far });
    cam.updateProjectionMatrix();
    light.position.copy(fit.position);
    light.target.position.copy(fit.target);
    light.target.updateMatrixWorld();
    light.parent?.add(light.target);
    light.shadow.mapSize.set(mapSize, mapSize);
    light.shadow.bias = -0.0003;
    light.shadow.normalBias = 0.03;
    light.shadow.radius = SUN_SHADOW_RADIUS;
    if (light.shadow.map) { light.shadow.map.dispose(); light.shadow.map = null; }
    // The rig changed: re-converge before freezing again.
    freeze.current = { signature: NaN, stable: 0, frozen: false };
    light.shadow.autoUpdate = true;
    if (import.meta.env.DEV) window.__livingEnterpriseSun = () => ({ frozen: !light.shadow.autoUpdate, focus, targetY: light.target.position.y });
    return () => { light.target.removeFromParent(); };
  }, [fit, mapSize, focus]);

  // Time of day (R-22): the colours and strengths of the lights that are already here follow the look; none is added.
  useFrame(({ scene }) => {
    if (applied.current === LIFE.version) return;
    applied.current = LIFE.version;
    const look = LIFE.look;
    sun.current?.color.set(look.sun);
    if (sun.current) sun.current.intensity = look.sunIntensity;
    if (hemi.current) { hemi.current.color.set(look.hemiSky); hemi.current.groundColor.set(look.hemiGround); hemi.current.intensity = look.hemiIntensity; }
    if (front.current) front.current.intensity = look.frontIntensity;
    scene.environmentIntensity = look.envIntensity;
  });

  useFrame(({ scene }) => {
    const light = sun.current;
    if (!light || ++frame.current % CHECK_EVERY) return;
    const was = freeze.current.frozen;
    freeze.current = nextFreeze(freeze.current, casterSignature(scene));
    if (freeze.current.frozen === was) return;
    light.shadow.autoUpdate = !freeze.current.frozen;
    // One last render with every caster where it now stands.
    if (freeze.current.frozen) light.shadow.needsUpdate = true;
  });

  return (
    <>
      {/* The rig belongs to the floor in focus (null: the whole tower), from the same floor view the building draws by. */}
      <group name="lighting" userData={{ floor: focus }}>
        {/* Cool sky fill from above, dusky ground bounce: low, so the sun keeps its contrast. */}
        <hemisphereLight ref={hemi} args={["#a8bfff", "#2a2230", RIG.hemi]} />
        <directionalLight ref={sun} castShadow intensity={RIG.sun} color="#ffb877" />
        {/* Soft fill from the street front, so faces turned to the room read (no shadow); near-neutral (look-2: the room's
            warm cast came from every fill being warm; the warmth is the sun's and the sunset's). */}
        <directionalLight ref={front} position={[8, 9, 26]} intensity={RIG.front} color="#f6f0ff" />
      </group>
      <Environment resolution={256} frames={1} environmentIntensity={RIG.env}>
        {/* Cool sky dome: the even blue the glass, monitors and metal pick up everywhere. */}
        <mesh scale={90}>
          <sphereGeometry args={[1, 32, 16]} />
          <meshBasicMaterial color={ENV.dome} side={THREE.BackSide} toneMapped={false} />
        </mesh>
        {/* Warm sunset strip low on the sun's side, with a hot core where the sun sits. */}
        <Lightformer form="rect" intensity={ENV.sunset} color="#ff8f52" position={[14, 3, -34]} scale={[80, 9, 1]} />
        <Lightformer form="circle" intensity={ENV.sun} color="#ffd2a0" position={[SUN_DIR.x * 40, SUN_DIR.y * 40, SUN_DIR.z * 40]} scale={6} />
        {/* The office's own light, overhead: soft neutral-white panels (each turned to the centre, so they read from below). */}
        {PANELS.map(([x, z]) => (
          <Lightformer key={`${x}:${z}`} form="rect" intensity={ENV.panels} color="#fff6ee" position={[x, 5, z]} scale={[7, 2.2, 1]} />
        ))}
        {/* Floor bounce, neutral, so undersides and metals keep their shape. */}
        <Lightformer form="rect" intensity={ENV.bounce} color="#56505e" position={[0, -6, 0]} scale={[60, 60, 1]} />
      </Environment>
    </>
  );
}
