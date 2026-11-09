/**
 * n8ao's half-resolution targets, rebuilt for current three.js and freed when n8ao replaces them (Effects.tsx mounts it
 * on the N8AO pass's ref).
 */
import * as THREE from "three";
import type { N8AOProps } from "@react-three/postprocessing";

export type AOPass = NonNullable<Extract<N8AOProps["ref"], { current: unknown }>["current"]>;
interface FullScreenQuad { dispose(): void }
interface HalfResTargets {
  configureHalfResTargets(): void;
  depthDownsampleTarget: THREE.WebGLRenderTarget | null;
  depthDownsampleQuad: FullScreenQuad | null;
  setSize(w: number, h: number): void;
  width: number;
  height: number;
}

const patched = new WeakSet<object>();

/**
 * n8ao 2.0.1 builds its half-resolution depth+normal target as a render target whose `texture`
 * getter returns the ARRAY of textures. three ≥ 0.17x reads `renderTarget.texture` as one texture,
 * so that target never binds and half-res AO broke the frame. Same target, built the current way
 * (`count: 2`; `textures[0]` depth as float red, `textures[1]` normals as half-float RGBA).
 *
 * n8ao's own `configureHalfResTargets` writes a new target and a new downsample quad over the old ones without
 * freeing them, on every reconfigure (each `halfRes` / sample / depth-type change). The ones it replaces, ours
 * included, are freed here (P1-5), so a reconfigure leaves exactly one of each on the GPU.
 */
export function fixHalfResTargets(pass: AOPass | null): void {
  if (!pass || patched.has(pass)) return;
  patched.add(pass);
  const p = pass as unknown as HalfResTargets;
  const original = p.configureHalfResTargets.bind(p);
  p.configureHalfResTargets = () => {
    const prevTarget = p.depthDownsampleTarget;
    const prevQuad = p.depthDownsampleQuad;
    original();
    if (prevQuad && prevQuad !== p.depthDownsampleQuad) prevQuad.dispose();
    if (prevTarget && prevTarget !== p.depthDownsampleTarget) prevTarget.dispose();
    const old = p.depthDownsampleTarget;
    if (!old) return;
    const t = new THREE.WebGLRenderTarget(Math.max(1, Math.floor(p.width / 2)), Math.max(1, Math.floor(p.height / 2)), { count: 2, depthBuffer: false, minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter });
    t.textures[0].format = THREE.RedFormat;
    t.textures[0].type = THREE.FloatType;
    t.textures[1].format = THREE.RGBAFormat;
    t.textures[1].type = THREE.HalfFloatType;
    old.dispose();
    p.depthDownsampleTarget = t;
  };
  // Already configured half-res before the patch: rebuild once.
  if (p.depthDownsampleTarget) { p.configureHalfResTargets(); p.setSize(p.width, p.height); }
}
