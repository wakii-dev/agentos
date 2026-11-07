/**
 * Pooled three.js state for work packets. One slot per packet on the floor: the card (a small
 * folder with the packet's title, always facing the camera), a soft glow behind it, the receiver's
 * monitor glow on docking, the "+1" inbox badge, and a thin floor trace of the route. Slots are
 * created once (MAX_PACKETS), reassigned when a new packet takes them, and driven per frame without
 * allocating. The objects are declared in JSX (PacketLayer.tsx) and registered through `objects`.
 */
import * as THREE from "three";
import { floorOf, floorY } from "@/engine/levels";
import { makeRadialTexture } from "../sceneMaterials";
import { cruiseAt, type PacketRoute } from "./route";

/** Samples along the floor trace (two vertices each). */
export const TRACE_SAMPLES = 64;
const TRACE_HALF_W = 0.07;
const TRACE_Y = 0.03;
/** The trace shows this far ahead of the packet and fades this far behind it, as fractions of the route. */
const TRACE_AHEAD = 0.35;
const TRACE_BEHIND = 0.14;

export const CARD_W = 0.92;
export const CARD_H = 0.34;
export const CARD_GEO = new THREE.PlaneGeometry(CARD_W, CARD_H);
export const GLOW_GEO = new THREE.PlaneGeometry(1.5, 1.5);
export const BADGE_GEO = new THREE.PlaneGeometry(0.42, 0.28);

let radial: THREE.Texture | null = null;
let badgeTex: THREE.Texture | null = null;
const radialTexture = () => (radial ??= makeRadialTexture());

function roundRect(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number): void {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

/** "+1" on a white pill; the material's colour tints the pill, the text stays dark. Drawn once. */
function badgeTexture(): THREE.Texture {
  if (badgeTex) return badgeTex;
  const c = document.createElement("canvas");
  c.width = 128; c.height = 84;
  const ctx = c.getContext("2d")!;
  ctx.fillStyle = "#ffffff";
  roundRect(ctx, 4, 4, 120, 76, 36);
  ctx.fill();
  ctx.fillStyle = "#0b1020";
  ctx.font = "700 52px system-ui, sans-serif";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText("+1", 64, 45);
  badgeTex = new THREE.CanvasTexture(c);
  badgeTex.colorSpace = THREE.SRGBColorSpace;
  return badgeTex;
}

const TRACE_VERT = /* glsl */ `
attribute float aS;
attribute float aSide;
varying float vS;
varying float vSide;
void main() { vS = aS; vSide = aSide; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }
`;

/** Brightest just ahead of the packet, fading further ahead; a short fading wake behind it; soft edges. */
const TRACE_FRAG = /* glsl */ `
uniform vec3 uColor;
uniform float uHead, uAhead, uBehind, uOpacity;
varying float vS;
varying float vSide;
void main() {
  float d = vS - uHead;
  float ahead = step(0.0, d) * (1.0 - smoothstep(0.0, uAhead, d));
  float behind = (1.0 - step(0.0, d)) * (1.0 - smoothstep(0.0, uBehind, -d));
  float a = max(ahead * 0.85, behind * 0.5) * (1.0 - abs(vSide)) * uOpacity;
  if (a < 0.01) discard;
  gl_FragColor = vec4(uColor, a);
}
`;

export interface PacketObjects {
  group: THREE.Group | null;
  card: THREE.Mesh | null;
  glow: THREE.Mesh | null;
  flash: THREE.Mesh | null;
  badge: THREE.Mesh | null;
  trace: THREE.Mesh | null;
}

export interface PacketSlot {
  key: string;
  route: PacketRoute | null;
  ambient: boolean;
  canvas: HTMLCanvasElement;
  cardTex: THREE.CanvasTexture;
  cardMat: THREE.MeshBasicMaterial;
  glowMat: THREE.MeshBasicMaterial;
  flashMat: THREE.MeshBasicMaterial;
  badgeMat: THREE.MeshBasicMaterial;
  traceMat: THREE.ShaderMaterial;
  traceGeo: THREE.BufferGeometry;
  objects: PacketObjects;
}

const additive = (map: THREE.Texture) => new THREE.MeshBasicMaterial({ map, toneMapped: false, transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false });

function traceGeometry(): THREE.BufferGeometry {
  const g = new THREE.BufferGeometry();
  const n = TRACE_SAMPLES;
  g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(n * 2 * 3), 3));
  g.setAttribute("aS", new THREE.BufferAttribute(new Float32Array(n * 2), 1));
  const side = new Float32Array(n * 2);
  for (let i = 0; i < n; i++) { side[i * 2] = -1; side[i * 2 + 1] = 1; }
  g.setAttribute("aSide", new THREE.BufferAttribute(side, 1));
  const index: number[] = [];
  for (let i = 0; i < n - 1; i++) { const a = i * 2; index.push(a, a + 1, a + 2, a + 1, a + 3, a + 2); }
  g.setIndex(index);
  return g;
}

export function createPacketSlot(): PacketSlot {
  const canvas = document.createElement("canvas");
  canvas.width = 512; canvas.height = 190;
  const cardTex = new THREE.CanvasTexture(canvas);
  cardTex.colorSpace = THREE.SRGBColorSpace;
  return {
    key: "",
    route: null,
    ambient: false,
    canvas,
    cardTex,
    cardMat: new THREE.MeshBasicMaterial({ map: cardTex, toneMapped: false, transparent: true, opacity: 0, depthWrite: false }),
    glowMat: additive(radialTexture()),
    flashMat: additive(radialTexture()),
    badgeMat: new THREE.MeshBasicMaterial({ map: badgeTexture(), toneMapped: false, transparent: true, opacity: 0, depthWrite: false }),
    traceMat: new THREE.ShaderMaterial({
      vertexShader: TRACE_VERT,
      fragmentShader: TRACE_FRAG,
      uniforms: { uColor: { value: new THREE.Color("#ffffff") }, uHead: { value: 0 }, uAhead: { value: TRACE_AHEAD }, uBehind: { value: TRACE_BEHIND }, uOpacity: { value: 0 } },
      transparent: true,
      depthWrite: false,
      toneMapped: false,
    }),
    traceGeo: traceGeometry(),
    objects: { group: null, card: null, glow: null, flash: null, badge: null, trace: null },
  };
}

export function disposePacketSlot(slot: PacketSlot): void {
  slot.cardTex.dispose();
  slot.cardMat.dispose();
  slot.glowMat.dispose();
  slot.flashMat.dispose();
  slot.badgeMat.dispose();
  slot.traceMat.dispose();
  slot.traceGeo.dispose();
}

/** The card's face: a folder in the sender's colour and, for a mission handoff, the title. */
function drawCard(slot: PacketSlot, title: string | null, hex: string): void {
  const ctx = slot.canvas.getContext("2d");
  if (!ctx) return;
  const { width: w, height: h } = slot.canvas;
  ctx.clearRect(0, 0, w, h);
  ctx.fillStyle = "rgba(10,14,26,0.92)";
  roundRect(ctx, 6, 6, w - 12, h - 12, 30);
  ctx.fill();
  ctx.lineWidth = 6;
  ctx.strokeStyle = hex;
  ctx.stroke();
  // A folder: tab and body, in the sender's colour.
  const fx = title ? 34 : w / 2 - 60;
  ctx.fillStyle = hex;
  roundRect(ctx, fx, 48, 52, 24, 8);
  ctx.fill();
  roundRect(ctx, fx, 62, 120, 84, 12);
  ctx.fill();
  if (title) {
    ctx.fillStyle = "#ffffff";
    ctx.font = "700 50px system-ui, sans-serif";
    ctx.textBaseline = "middle";
    ctx.fillText(title, 178, h / 2 + 4, w - 178 - 30);
  }
  slot.cardTex.needsUpdate = true;
}

/** Fill the floor trace along the aisle part of the route; `aS` is the fraction of the whole route. */
function fillTrace(slot: PacketSlot, route: PacketRoute): void {
  const pos = slot.traceGeo.getAttribute("position") as THREE.BufferAttribute;
  const s = slot.traceGeo.getAttribute("aS") as THREE.BufferAttribute;
  const [a, b] = route.aisle;
  const len = route.length || 1;
  let seg = 1;
  for (let i = 0; i < TRACE_SAMPLES; i++) {
    const d = a + ((b - a) * i) / (TRACE_SAMPLES - 1);
    while (seg < route.plan.length - 1 && route.cum[seg] < d) seg++;
    const p = route.plan[seg - 1];
    const q = route.plan[seg];
    const sl = route.cum[seg] - route.cum[seg - 1] || 1;
    const k = (d - route.cum[seg - 1]) / sl;
    const x = p[0] + (q[0] - p[0]) * k;
    const z = p[1] + (q[1] - p[1]) * k;
    const tx = (q[0] - p[0]) / sl;
    const tz = (q[1] - p[1]) / sl;
    // On the floor the packet is over (three floors: the leg on each floor lies on its own slab).
    const y = floorY(floorOf(cruiseAt(route, d))) + TRACE_Y;
    pos.setXYZ(i * 2, x - tz * TRACE_HALF_W, y, z + tx * TRACE_HALF_W);
    pos.setXYZ(i * 2 + 1, x + tz * TRACE_HALF_W, y, z - tx * TRACE_HALF_W);
    s.setX(i * 2, d / len);
    s.setX(i * 2 + 1, d / len);
  }
  pos.needsUpdate = true;
  s.needsUpdate = true;
}

const _c = new THREE.Color();
const _white = new THREE.Color("#ffffff");

/** Give a slot to a new packet: its route, colour and title. Not per frame: only when the packet changes. */
export function assignPacket(slot: PacketSlot, key: string, route: PacketRoute, hex: string, title: string | null, ambient: boolean): void {
  slot.key = key;
  slot.route = route;
  slot.ambient = ambient;
  drawCard(slot, title, hex);
  _c.set(hex);
  slot.glowMat.color.copy(_c).multiplyScalar(0.9);
  slot.flashMat.color.copy(_c).lerp(_white, 0.25).multiplyScalar(1.6);
  slot.badgeMat.color.copy(_c).lerp(_white, 0.35);
  (slot.traceMat.uniforms.uColor.value as THREE.Color).copy(_c);
  fillTrace(slot, route);
}
