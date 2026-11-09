/**
 * The three.js side of work packets drawn as light (glow.ts says where each dot is): ONE instanced
 * mesh of camera-facing sprites per floor, so every packet, trail, page and docking flash on a floor
 * costs one draw call and a floor that is not in view costs none. Each mesh carries
 * `userData.floor` (the floor-integrity check reads it) and only ever holds dots of its own floor.
 * Unlit, depth-tested (a wall or a slab hides the light behind it), no depth write.
 * One premultiplied blend does the three looks in that one call: a glow adds (alpha 0), a soft trail dot
 * lies over the picture in its own colour (so it keeps its hue on a bright sky, where adding light only
 * turns it pale), and a page covers what is behind it, so it reads as paper and not as a flare.
 * Created once, driven per frame without allocating.
 */
import * as THREE from "three";
import { FLOORS, type FloorIndex } from "@/engine/levels";
import { HEAD_M, TAIL_DOTS } from "./glow";
import { MAX_PACKETS } from "./timeline";

/** The packet's height on screen (m): its head's glow sprite (read by src/scene/humanDigital.test.ts). */
export const CARD_H = HEAD_M;

/** Dots one floor can hold: every packet's head, trail and flash. */
export const DOTS_PER_FLOOR = MAX_PACKETS * (TAIL_DOTS + 3);

/** How a dot is drawn. */
export const DOT_GLOW = 0;
export const DOT_SOFT = 1;
export const DOT_PAGE = 2;
/** A glow drawn over what stands in front of it: a monitor's edge cut the depth-tested docking glow into a column with a hard vertical side (rings review, follow.png). */
export const DOT_UNCUT = 3;
export type DotMode = typeof DOT_GLOW | typeof DOT_SOFT | typeof DOT_PAGE | typeof DOT_UNCUT;
/** The page's share of its sprite's height: the sheet with a little clear room round it. */
export const PAGE_CELL = 0.82;

/** The sheet: a white page with a folded corner and lines of text in the status colour, its aspect that of a real page (1 : 1.3). Premultiplied. */
function makePageTexture(accent: string): THREE.CanvasTexture {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 256;
  const c = canvas.getContext("2d")!;
  const h = 256 * PAGE_CELL;
  const w = h / 1.3;
  const [x, y] = [(256 - w) / 2, (256 - h) / 2];
  const fold = w * 0.26;
  c.beginPath();
  c.moveTo(x, y);
  c.lineTo(x + w - fold, y);
  c.lineTo(x + w, y + fold);
  c.lineTo(x + w, y + h);
  c.lineTo(x, y + h);
  c.closePath();
  c.fillStyle = "#f4f7fb";
  c.fill();
  c.lineWidth = 7;
  c.strokeStyle = accent;
  c.stroke();
  // The fold.
  c.beginPath();
  c.moveTo(x + w - fold, y);
  c.lineTo(x + w - fold, y + fold);
  c.lineTo(x + w, y + fold);
  c.closePath();
  c.fillStyle = "#c9d6e6";
  c.fill();
  c.stroke();
  // Lines of text, thick enough to survive at 50 px.
  c.fillStyle = accent;
  [0.34, 0.48, 0.62, 0.76].forEach((at, i) => c.fillRect(x + w * 0.16, y + h * at, w * (i === 3 ? 0.42 : 0.68), h * 0.055));
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.premultiplyAlpha = true;
  return tex;
}

const VERTEX = /* glsl */ `
  attribute vec2 aDot;
  varying vec2 vUv; varying vec3 vTint; varying vec2 vDot;
  void main() {
    vUv = uv;
    vTint = instanceColor;
    vDot = aDot;
    gl_Position = projectionMatrix * modelViewMatrix * instanceMatrix * vec4(position, 1.0);
    if (aDot.x > 2.5) gl_Position.z = -gl_Position.w * 0.9999;
  }`;
const FRAGMENT = /* glsl */ `
  uniform sampler2D uPage;
  varying vec2 vUv; varying vec3 vTint; varying vec2 vDot;
  void main() {
    if (vDot.x > 1.5 && vDot.x < 2.5) {
      vec4 t = texture2D(uPage, vUv);
      gl_FragColor = vec4(t.rgb * vTint, t.a * vDot.y);
    } else {
      // The glow's soft round: hot at the centre, gone at the sprite's edge.
      float r = length(vUv - 0.5) * 2.0;
      float g = r < 0.35 ? mix(0.9, 0.35, r / 0.35) : mix(0.35, 0.0, clamp((r - 0.35) / 0.65, 0.0, 1.0));
      gl_FragColor = vec4(vTint * g, vDot.x > 0.5 && vDot.x < 1.5 ? g * vDot.y : 0.0);
    }
    #include <colorspace_fragment>
  }`;

export interface FloorLights {
  floor: FloorIndex;
  mesh: THREE.InstancedMesh;
  /** Per dot: its mode and its opacity (a glow has none). */
  dot: THREE.InstancedBufferAttribute;
  /** Dots written this frame. */
  n: number;
}

export interface PacketLights {
  floors: Record<FloorIndex, FloorLights>;
  material: THREE.ShaderMaterial;
  page: THREE.Texture;
}

export function createPacketLights(accent: string): PacketLights {
  const page = makePageTexture(accent);
  const material = new THREE.ShaderMaterial({
    uniforms: { uPage: { value: page } }, vertexShader: VERTEX, fragmentShader: FRAGMENT, transparent: true, depthWrite: false, toneMapped: false,
    blending: THREE.CustomBlending, blendEquation: THREE.AddEquation, blendSrc: THREE.OneFactor, blendDst: THREE.OneMinusSrcAlphaFactor, blendSrcAlpha: THREE.OneFactor, blendDstAlpha: THREE.OneMinusSrcAlphaFactor,
  });
  const floors = {} as Record<FloorIndex, FloorLights>;
  for (const floor of FLOORS) {
    // Its own plane per floor: the per-dot attribute lives on the geometry.
    const geometry = new THREE.PlaneGeometry(1, 1);
    const dot = new THREE.InstancedBufferAttribute(new Float32Array(DOTS_PER_FLOOR * 2), 2);
    dot.setUsage(THREE.DynamicDrawUsage);
    geometry.setAttribute("aDot", dot);
    const mesh = new THREE.InstancedMesh(geometry, material, DOTS_PER_FLOOR);
    mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    mesh.instanceColor = new THREE.InstancedBufferAttribute(new Float32Array(DOTS_PER_FLOOR * 3), 3);
    mesh.instanceColor.setUsage(THREE.DynamicDrawUsage);
    mesh.count = 0;
    mesh.visible = false;
    // Instances move every frame: the mesh's own bounds would be stale.
    mesh.frustumCulled = false;
    mesh.renderOrder = 4;
    mesh.name = `packet-lights-${floor}`;
    mesh.userData.floor = floor;
    floors[floor] = { floor, mesh, dot, n: 0 };
  }
  return { floors, material, page };
}

export function disposePacketLights(l: PacketLights): void {
  for (const f of FLOORS) { l.floors[f].mesh.geometry.dispose(); l.floors[f].mesh.dispose(); }
  l.page.dispose();
  l.material.dispose();
}

export function beginFrame(l: PacketLights): void {
  for (const f of FLOORS) l.floors[f].n = 0;
}

const _m = new THREE.Matrix4();
const _p = new THREE.Vector3();
const _s = new THREE.Vector3();

/** One dot on `floor`, facing the camera, `color` × `gain` (linear HDR), drawn as `mode` at `opacity`. False when the floor is full. */
export function addDot(l: PacketLights, floor: FloorIndex, x: number, y: number, z: number, size: number, color: THREE.Color, gain: number, facing: THREE.Quaternion, mode: DotMode = DOT_GLOW, opacity = 0): boolean {
  const f = l.floors[floor];
  if (f.n >= DOTS_PER_FLOOR) return false;
  _m.compose(_p.set(x, y, z), facing, _s.setScalar(size));
  f.mesh.setMatrixAt(f.n, _m);
  const c = f.mesh.instanceColor!;
  c.setXYZ(f.n, color.r * gain, color.g * gain, color.b * gain);
  f.dot.setXY(f.n, mode, opacity);
  f.n++;
  return true;
}

/** Publish the frame's dots: a floor with none is not drawn at all. */
export function endFrame(l: PacketLights): void {
  for (const fl of FLOORS) {
    const f = l.floors[fl];
    f.mesh.count = f.n;
    f.mesh.visible = f.n > 0;
    if (f.n > 0) {
      f.mesh.instanceMatrix.needsUpdate = true;
      f.mesh.instanceColor!.needsUpdate = true;
      f.dot.needsUpdate = true;
    }
  }
}
