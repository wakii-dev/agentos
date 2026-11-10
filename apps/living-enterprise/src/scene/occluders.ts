/**
 * Pillars and plants step aside for the view. Anything standing between the camera and the people
 * on show, or so close to the lens that it fills the frame, goes: it fades out with real alpha and is
 * then not drawn at all, and comes back the same way. Gate 6B blind review: the screen-door dither this
 * replaced left a dotted "ghost" column across the floor-1 view. The solid pass drops a fading instance
 * (its vertices collapse in the vertex shader: no discard, no pattern); a transparent twin of the same
 * instanced mesh, drawn after the glass, shows only the instances in mid-fade, and only while one is.
 * Cosmetic and per-frame by design: the figures' own poses stay pure functions of time.
 *
 * Never a ghost (final-fix, owner: "ghosting rejected"): the review still saw see-through columns, held mid-fade. Two
 * causes: the fade took about 0.8 s, so a still frame soon after a camera move caught a column half there; and the goal
 * flipped every few frames while a sight line grazed a column (a person walking by, the tour moving), so it hovered in
 * between. Now the fade is quick (FADE_PER_S: about 0.2 s, a dissolve, not a translucent object), and the goal holds
 * (`stepAsideGoal`): once aside it stays aside HOLD_ASIDE_S, and comes back only after CLEAR_FOR_S clear in a row.
 */
import { useEffect, useRef, type RefObject } from "react";
import * as THREE from "three";
import { useFrame, useThree } from "@react-three/fiber";
import { OFFICE } from "@/engine/presets";
import { useStore } from "@/engine/store";
import { poseNow } from "./encounters";
import type { P2 } from "./floorplan";
import { findPerson, peopleOf } from "./people";
import { podsOf } from "./pods";

export interface Occluder { x: number; z: number; r: number }

export interface View { camera: P2; forward: P2; subjects: P2[] }

/** Closer than this, an occluder in view is a wall across the frame, whatever it is hiding. */
const NEAR_M = 6.5;
/** Half the horizontal field of view at 16:10 and a little more, as a cosine. */
const IN_VIEW_COS = Math.cos((44 * Math.PI) / 180);
/** How close a sight line may pass by an occluder's surface. */
const SIGHT_MARGIN_M = 0.5;
/** Where an occluder in the way ends up: not drawn (no see-through ghost of it either). */
export const STEPPED_ASIDE = 0;
/** At or above: drawn solid. Below `GONE`: not drawn. Between: drawn by the transparent twin, at that alpha. */
const SOLID = 0.995;
const GONE = 0.005;
/** Drawn after the glass (finishes.ts RENDER_ORDER: glass 1, halo 3): a fading column is nearer than the curtain wall. */
const GHOST_RENDER_ORDER = 4;
/** The fade's rate (1/s, exponential): solid to gone in about 0.2 s. */
export const FADE_PER_S = 25;
/** Once stepped aside, an occluder stays aside at least this long (s)… */
export const HOLD_ASIDE_S = 1.5;
/** …and comes back only once it has been clear of the view this long in a row (s). */
export const CLEAR_FOR_S = 0.6;

/** One occluder's goal over time: aside since when, clear since when (s, the frame clock). */
export interface AsideState { goal: number; asideAt: number; clearSince: number | null }

/** The next goal (1 solid, STEPPED_ASIDE) for an occluder that `occluding` now, at `t` s. Pure; mutates `st`. */
export function stepAsideGoal(st: AsideState, occluding: boolean, t: number): number {
  if (occluding) {
    if (st.goal !== STEPPED_ASIDE) st.asideAt = t;
    st.goal = STEPPED_ASIDE;
    st.clearSince = null;
    return st.goal;
  }
  st.clearSince ??= t;
  if (st.goal === STEPPED_ASIDE && t - st.asideAt >= HOLD_ASIDE_S && t - st.clearSince >= CLEAR_FOR_S) st.goal = 1;
  return st.goal;
}

export function occludes(o: Occluder, view: View): boolean {
  const dx = o.x - view.camera[0];
  const dz = o.z - view.camera[1];
  const dist = Math.hypot(dx, dz);
  if (dist < 0.01) return true;
  const cos = (dx * view.forward[0] + dz * view.forward[1]) / dist;
  if (dist < NEAR_M && cos > IN_VIEW_COS) return true;
  for (const [sx, sz] of view.subjects) {
    const lx = sx - view.camera[0];
    const lz = sz - view.camera[1];
    const len = Math.hypot(lx, lz);
    if (len < 0.01) continue;
    const along = (dx * lx + dz * lz) / len;
    // Only what stands in front of the subject: behind them it hides nothing.
    if (along <= 0 || along >= len - o.r) continue;
    if (Math.abs(dx * lz - dz * lx) / len < o.r + SIGHT_MARGIN_M) return true;
  }
  return false;
}

/**
 * One material for anything that can fade; a per-instance `aFade`, 1 solid … 0 gone. It draws the solid
 * instances only: one that has begun to fade collapses to a point (nothing rasterised) and its transparent
 * twin (`ghostOf`) takes over until it is gone.
 */
export function fadeMaterial(params: THREE.MeshStandardMaterialParameters): THREE.MeshStandardMaterial {
  const m = new THREE.MeshStandardMaterial(params);
  m.onBeforeCompile = (shader) => {
    shader.vertexShader = `attribute float aFade;\n${shader.vertexShader}`.replace("#include <begin_vertex>", `#include <begin_vertex>\n  if (aFade < ${SOLID}) transformed = vec3(0.0);`);
  };
  m.customProgramCacheKey = () => "occluder-fade-2";
  return m;
}

const ghosts = new WeakMap<THREE.Material, THREE.MeshStandardMaterial>();

/** The transparent twin of a fade material: only the instances in mid-fade, at their own alpha, depth-tested, not depth-writing. */
export function ghostOf(base: THREE.MeshStandardMaterial): THREE.MeshStandardMaterial {
  let g = ghosts.get(base);
  if (g) return g;
  g = base.clone();
  g.transparent = true;
  g.depthWrite = false;
  g.onBeforeCompile = (shader) => {
    shader.vertexShader = `attribute float aFade;\nvarying float vFade;\n${shader.vertexShader}`.replace(
      "#include <begin_vertex>",
      `#include <begin_vertex>\n  vFade = aFade;\n  if (aFade >= ${SOLID} || aFade < ${GONE}) transformed = vec3(0.0);`,
    );
    shader.fragmentShader = `varying float vFade;\n${shader.fragmentShader}`.replace("#include <color_fragment>", "#include <color_fragment>\n  diffuseColor.a *= vFade;");
  };
  g.customProgramCacheKey = () => "occluder-ghost-1";
  ghosts.set(base, g);
  return g;
}

/** Which way an instance at this fade level is drawn. */
export function fadeStage(level: number): "solid" | "fading" | "gone" {
  return level >= SOLID ? "solid" : level < GONE ? "gone" : "fading";
}

/** A private copy of a geometry with its fade attribute: one value per instance, starting solid. */
export function fadeGeometry(geometry: THREE.BufferGeometry, instances: number): THREE.BufferGeometry {
  const g = geometry.clone();
  g.setAttribute("aFade", new THREE.InstancedBufferAttribute(new Float32Array(instances).fill(1), 1));
  return g;
}

const _target = new THREE.Vector3();
const _dir = new THREE.Vector3();

/** The transparent twin of an instanced mesh, as its child: same geometry, instances and colours, the ghost material. */
function twinOf(mesh: THREE.InstancedMesh, twins: Map<THREE.InstancedMesh, THREE.InstancedMesh>): THREE.InstancedMesh {
  let twin = twins.get(mesh);
  if (!twin) {
    twin = new THREE.InstancedMesh(mesh.geometry, ghostOf(mesh.material as THREE.MeshStandardMaterial), mesh.count);
    twin.name = `${mesh.name || "occluder"}-fading`;
    twin.renderOrder = GHOST_RENDER_ORDER;
    twin.castShadow = false;
    twin.receiveShadow = mesh.receiveShadow;
    // Shown only while something fades, and then it is in front of the camera.
    twin.frustumCulled = false;
    twin.raycast = () => {};
    twin.visible = false;
    mesh.add(twin);
    twins.set(mesh, twin);
  }
  // The owner may rebuild its geometry or instances; the twin always draws exactly what it does.
  twin.geometry = mesh.geometry;
  twin.instanceMatrix = mesh.instanceMatrix;
  twin.instanceColor = mesh.instanceColor;
  twin.count = mesh.count;
  return twin;
}

/**
 * Drives `aFade` on the given meshes. Each entry says how many of its instances belong to each
 * occluder, in order: a column is one instance, a plant is one pot and many leaves.
 */
export function useOccluderFade(items: Occluder[], meshes: { ref: RefObject<THREE.InstancedMesh | null>; perItem: number }[], floorY = 0): void {
  const controls = useThree((s) => s.controls) as unknown as { getTarget?: (v: THREE.Vector3) => THREE.Vector3 } | null;
  const level = useRef(items.map(() => 1));
  const goal = useRef(items.map(() => 1));
  const aside = useRef<AsideState[]>(items.map(() => ({ goal: 1, asideAt: 0, clearSince: null })));
  const tick = useRef(0);
  const twins = useRef(new Map<THREE.InstancedMesh, THREE.InstancedMesh>());
  useEffect(() => {
    level.current = items.map(() => 1);
    goal.current = items.map(() => 1);
    aside.current = items.map(() => ({ goal: 1, asideAt: 0, clearSince: null }));
  }, [items]);
  useEffect(() => {
    const map = twins.current;
    // Removed, not disposed: the twin shares its owner's instance buffers, which the renderer frees with the owner.
    return () => { for (const [mesh, twin] of map) mesh.remove(twin); map.clear(); };
  }, []);
  useFrame(({ camera, clock }, dt) => {
    const s = useStore.getState();
    if (tick.current++ % 5 === 0) {
      // Inside the storey is what matters (`floorY`: its walking surface): from the air, a column in view is just part of it.
      const inside = Math.abs(camera.position.x) < OFFICE.width / 2 && Math.abs(camera.position.z) < OFFICE.depth / 2 && camera.position.y > floorY && camera.position.y < floorY + OFFICE.wallHeight;
      if (!inside) {
        // From outside nothing is in the way: back at once, the hold is for a camera inside the storey.
        goal.current.fill(1);
        for (const a of aside.current) { a.goal = 1; a.clearSince = null; }
      } else {
        const subjects: P2[] = [];
        if (s.intro === "done" && controls?.getTarget) { controls.getTarget(_target); subjects.push([_target.x, _target.z]); }
        // The pods are the story of the floor: nothing stands between the camera and their heads.
        for (const pod of podsOf(s)) subjects.push(pod.head);
        const selected = findPerson(s, s.selectedWorkerId);
        if (selected) subjects.push([selected.workstation.position[0], selected.workstation.position[2]]);
        for (const p of peopleOf(s)) {
          const pose = poseNow(s, p.id);
          if (pose && pose.activity !== "desk") subjects.push([pose.x, pose.z]);
        }
        camera.getWorldDirection(_dir);
        const len = Math.hypot(_dir.x, _dir.z) || 1;
        const view: View = { camera: [camera.position.x, camera.position.z], forward: [_dir.x / len, _dir.z / len], subjects };
        items.forEach((o, i) => { goal.current[i] = stepAsideGoal(aside.current[i], occludes(o, view), clock.elapsedTime); });
      }
    }
    const k = s.reducedMotion ? 1 : 1 - Math.exp(-dt * FADE_PER_S);
    let changed = false;
    level.current.forEach((v, i) => {
      if (v === goal.current[i]) return;
      const next = v + (goal.current[i] - v) * k;
      level.current[i] = Math.abs(next - goal.current[i]) < 0.01 ? goal.current[i] : next;
      changed = true;
    });
    if (!changed) return;
    const fading = level.current.some((v) => fadeStage(v) === "fading");
    for (const { ref, perItem } of meshes) {
      const mesh = ref.current;
      const attr = mesh?.geometry.getAttribute("aFade") as THREE.InstancedBufferAttribute | undefined;
      if (!mesh || !attr) continue;
      level.current.forEach((v, i) => { for (let n = 0; n < perItem; n++) attr.setX(i * perItem + n, v); });
      attr.needsUpdate = true;
      twinOf(mesh, twins.current).visible = fading;
    }
  });
}
