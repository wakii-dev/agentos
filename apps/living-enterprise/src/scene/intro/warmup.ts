/**
 * Everything the tour will show, made ready before it moves, so nothing stalls mid-tour (owner bar: no
 * hitch). First the scene is let settle: nothing loading (three's default loading manager, as drei's
 * `useProgress` reads it) and no new material in the scene for SETTLE_FRAMES frames, so what arrives late
 * (the people's rigged model replaces their stand-ins once it has loaded) is in before the warm-up, not
 * built and compiled mid-tour. Then every texture of the scene is uploaded (`initTexture`), every
 * material's program compiled for the objects that use it, lights and fog included (`compileAsync`, in
 * parallel where the browser offers KHR_parallel_shader_compile; it walks hidden objects too), every
 * skinned mesh's bounds computed (three computes them, vertex by vertex through the bones, the first time
 * one is tested against the view), and the whole scene drawn once into a tiny off-screen target from high
 * above with a wide lens, hidden objects included, which uploads the geometry buffers and builds the
 * shadow pass's programs that `compile` leaves for the first real frame. The first picture is already on
 * screen while this runs (the tour holds its opening frame). Resolves within `maxMs` whatever happens.
 */
import * as THREE from "three";
import { useProgress } from "@react-three/drei";
import { figuresPending } from "../figureGate";

const TEXTURE_KEYS = ["map", "emissiveMap", "normalMap", "roughnessMap", "metalnessMap", "aoMap", "alphaMap", "lightMap", "bumpMap", "envMap", "specularMap", "displacementMap"] as const;

/** Frames the scene must hold still (nothing loading, no new material) before it is warmed. */
export const SETTLE_FRAMES = 20;
/** …but the tour never waits longer than this for it (ms). */
export const SETTLE_MAX_MS = 6000;

export interface Settle { materials: number; still: number; since: number | null }
export const newSettle = (): Settle => ({ materials: -1, still: 0, since: null });

const materialsOf = (o: THREE.Object3D): THREE.Material[] => {
  const mat = (o as THREE.Mesh).material;
  return Array.isArray(mat) ? mat : mat ? [mat] : [];
};

/** One frame of waiting for the scene to settle; true once it has (or the wait is over). */
export function settled(st: Settle, scene: THREE.Object3D, now: number): boolean {
  st.since ??= now;
  const seen = new Set<string>();
  scene.traverse((o) => { for (const m of materialsOf(o)) seen.add(m.uuid); });
  // Loading: anything three's loading manager tracks, or a person still standing in for their rigged figure (figureGate.ts).
  const loading = useProgress.getState().active || figuresPending() > 0;
  st.still = loading || seen.size !== st.materials ? 0 : st.still + 1;
  st.materials = seen.size;
  return st.still >= SETTLE_FRAMES || now - st.since > SETTLE_MAX_MS;
}

/** Every texture any material in the scene samples (its maps and its shader uniforms). */
export function texturesOf(scene: THREE.Object3D): Set<THREE.Texture> {
  const out = new Set<THREE.Texture>();
  const add = (v: unknown) => { if (v instanceof THREE.Texture) out.add(v); };
  scene.traverse((o) => {
    for (const m of materialsOf(o)) {
      const rec = m as unknown as Record<string, unknown>;
      for (const k of TEXTURE_KEYS) add(rec[k]);
      const uniforms = (m as THREE.ShaderMaterial).uniforms;
      if (uniforms) for (const u of Object.values(uniforms)) add(u?.value);
    }
  });
  return out;
}

export interface WarmReport { textures: number; materials: number; skinned: number; ms: number; timedOut: boolean }

/** One draw of the whole scene, hidden objects included, off screen: geometry uploaded, shadow programs built. */
function drawEverything(gl: THREE.WebGLRenderer, scene: THREE.Scene): void {
  const hidden: THREE.Object3D[] = [];
  scene.traverse((o) => { if (!o.visible) hidden.push(o); });
  for (const o of hidden) o.visible = true;
  const target = new THREE.WebGLRenderTarget(64, 64);
  const wide = new THREE.PerspectiveCamera(110, 1, 0.5, 6000);
  wide.position.set(0, 64, 58);
  wide.lookAt(0, 4, 0);
  const prev = gl.getRenderTarget();
  try {
    gl.setRenderTarget(target);
    gl.render(scene, wide);
  } finally {
    gl.setRenderTarget(prev);
    target.dispose();
    // Back as they were, in the same task: no frame is ever drawn with them shown.
    for (const o of hidden) o.visible = false;
  }
}

export async function warmScene(gl: THREE.WebGLRenderer, scene: THREE.Scene, camera: THREE.Camera, maxMs = 2500): Promise<WarmReport> {
  const t0 = performance.now();
  const textures = texturesOf(scene);
  for (const tex of textures) gl.initTexture(tex);
  let skinned = 0;
  scene.traverse((o) => {
    const s = o as THREE.SkinnedMesh;
    if (s.isSkinnedMesh && s.boundingSphere === null) { s.computeBoundingSphere(); skinned++; }
  });
  let materials = 0;
  const compile = gl.compileAsync(scene, camera).then(() => { scene.traverse((o) => { if ((o as THREE.Mesh).material) materials++; }); });
  const timeout = new Promise<"timeout">((done) => window.setTimeout(() => done("timeout"), maxMs));
  const result = await Promise.race([compile.then(() => "ok" as const), timeout]);
  if (result === "ok") drawEverything(gl, scene);
  return { textures: textures.size, materials, skinned, ms: performance.now() - t0, timedOut: result === "timeout" };
}
