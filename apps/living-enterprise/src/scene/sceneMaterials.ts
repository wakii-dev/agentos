/**
 * Shared geometries, material cache and procedural textures (no external assets). Materials
 * handed out here are SHARED — never mutate them per instance; per-state tints get their own
 * material in the component that owns the state.
 */
import * as THREE from "three";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import { COMPANY_LOGO, PLATE_WHITE } from "@/demo/brands";
import { COMPANY_COPY } from "@/demo/company";
import { t } from "@/i18n";
import { loadLogoImage } from "./brandTextures";
import { SHARED_UNIFORMS } from "./sharedUniforms";

/** How far X-Ray takes the architecture towards a cool, dim grey (at uXray = 1): the people and the lit departments stand out. */
export const XRAY_MUTE = 0.78;

/**
 * The one X-Ray uniform on a building material (spec R-24): at `uXray` 1 the surface is a dim, cool grey, so
 * the departments' floors lit by the lens and the people (whose materials are not touched) carry the picture.
 * A uniform only: turning X-Ray on compiles nothing and adds no draw call. Chains a hook already set.
 */
export function withXray<T extends THREE.Material>(m: T): T {
  const prev = m.onBeforeCompile.bind(m);
  m.onBeforeCompile = (shader, renderer) => {
    prev(shader, renderer);
    shader.uniforms.uXray = SHARED_UNIFORMS.uXray;
    shader.fragmentShader = `uniform float uXray;\n${shader.fragmentShader}`.replace(
      "#include <dithering_fragment>",
      `#include <dithering_fragment>
  float xrayL = dot(gl_FragColor.rgb, vec3(0.2126, 0.7152, 0.0722));
  gl_FragColor.rgb = mix(gl_FragColor.rgb, vec3(0.30, 0.36, 0.48) * (0.18 + 0.5 * xrayL), uXray * ${XRAY_MUTE.toFixed(2)});`,
    );
  };
  const key = m.customProgramCacheKey.bind(m);
  m.customProgramCacheKey = () => `${key()}|xray-1`;
  return m;
}

const standardCache = new Map<string, THREE.MeshStandardMaterial>();
const glowCache = new Map<string, THREE.MeshBasicMaterial>();

export function standardMat(color: string, roughness = 0.6, metalness = 0.05, extra?: { envMapIntensity?: number }): THREE.MeshStandardMaterial {
  const key = `${color}|${roughness}|${metalness}|${extra?.envMapIntensity ?? 1}`;
  let m = standardCache.get(key);
  if (!m) {
    m = new THREE.MeshStandardMaterial({ color, roughness, metalness, envMapIntensity: extra?.envMapIntensity ?? 1 });
    standardCache.set(key, m);
  }
  return m;
}

/** Unlit emissive-looking material; `intensity` > 1 pushes it over the bloom threshold. */
export function glowMat(hex: string, intensity = 1, opacity = 1, additive = false): THREE.MeshBasicMaterial {
  const key = `${hex}|${intensity}|${opacity}|${additive}`;
  let m = glowCache.get(key);
  if (!m) {
    m = new THREE.MeshBasicMaterial({
      color: new THREE.Color(hex).multiplyScalar(intensity),
      toneMapped: false,
      transparent: opacity < 1 || additive,
      opacity,
      depthWrite: !(opacity < 1 || additive),
      blending: additive ? THREE.AdditiveBlending : THREE.NormalBlending,
    });
    glowCache.set(key, m);
  }
  return m;
}

/** Muted version of a colour for OFFLINE workers (saturation and lightness reduced). */
export function desaturate(hex: string): string {
  const c = new THREE.Color(hex);
  const hsl = { h: 0, s: 0, l: 0 };
  c.getHSL(hsl);
  c.setHSL(hsl.h, hsl.s * 0.2, hsl.l * 0.55);
  return `#${c.getHexString()}`;
}

export function mix(hexA: string, hexB: string, t: number): string {
  return `#${new THREE.Color(hexA).lerp(new THREE.Color(hexB), t).getHexString()}`;
}

const geoCache = new Map<string, THREE.BufferGeometry>();
function cached<T extends THREE.BufferGeometry>(key: string, make: () => T): T {
  let g = geoCache.get(key) as T | undefined;
  if (!g) { g = make(); geoCache.set(key, g); }
  return g;
}

export const geo = {
  box: (w: number, h: number, d: number) => cached(`box|${w}|${h}|${d}`, () => new THREE.BoxGeometry(w, h, d)),
  /** Soft-edged box for upholstery, so furniture stops reading as extruded blocks. */
  rounded: (w: number, h: number, d: number, r = 0.05) => cached(`rbox|${w}|${h}|${d}|${r}`, () => new RoundedBoxGeometry(w, h, d, 3, r)),
  sphere: (r: number, ws = 24, hs = 16) => cached(`sph|${r}|${ws}|${hs}`, () => new THREE.SphereGeometry(r, ws, hs)),
  halfSphere: (r: number) => cached(`hsph|${r}`, () => new THREE.SphereGeometry(r, 24, 12, 0, Math.PI * 2, 0, Math.PI * 0.55)),
  capsule: (r: number, len: number) => cached(`cap|${r}|${len}`, () => new THREE.CapsuleGeometry(r, len, 4, 12)),
  cylinder: (rt: number, rb: number, h: number, seg = 20) => cached(`cyl|${rt}|${rb}|${h}|${seg}`, () => new THREE.CylinderGeometry(rt, rb, h, seg)),
  cone: (r: number, h: number, seg = 10) => cached(`cone|${r}|${h}|${seg}`, () => new THREE.ConeGeometry(r, h, seg)),
  torus: (r: number, tube: number, rs = 8, ts = 32) => cached(`tor|${r}|${tube}|${rs}|${ts}`, () => new THREE.TorusGeometry(r, tube, rs, ts)),
  plane: (w: number, h: number) => cached(`pl|${w}|${h}`, () => new THREE.PlaneGeometry(w, h)),
  /** Plane lying flat, normal +y (floor decals) or -y (ceiling fixtures). */
  flatPlane: (w: number, h: number, faceDown = false) => cached(`fpl|${w}|${h}|${faceDown}`, () => new THREE.PlaneGeometry(w, h).rotateX(faceDown ? Math.PI / 2 : -Math.PI / 2)),
};

const FONT = "-apple-system, BlinkMacSystemFont, 'SF Pro Text', 'Segoe UI', Roboto, 'Helvetica Neue', sans-serif";

function canvas2d(w: number, h: number): [HTMLCanvasElement, CanvasRenderingContext2D] {
  const c = document.createElement("canvas");
  c.width = w;
  c.height = h;
  const ctx = c.getContext("2d");
  if (!ctx) throw new Error("scene: 2D canvas context unavailable (procedural textures need it)");
  return [c, ctx];
}

/** Text label texture (system font, 4:1), for floor zone names. */
export function makeTextTexture(text: string, color: string): THREE.CanvasTexture {
  const [c, ctx] = canvas2d(1024, 256);
  ctx.clearRect(0, 0, c.width, c.height);
  const label = text.toUpperCase();
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  // Shrink to fit, spacing with it: long names at full size overflowed the canvas and lost their ends.
  let size = 112;
  const setFont = () => {
    ctx.font = `700 ${size}px ${FONT}`;
    if ("letterSpacing" in ctx) ctx.letterSpacing = `${Math.round(size * 0.07)}px`;
  };
  setFont();
  while (size > 24 && ctx.measureText(label).width > c.width - 56) {
    size -= 3;
    setFont();
  }
  ctx.fillStyle = color;
  ctx.globalAlpha = 0.95;
  ctx.fillText(label, c.width / 2, c.height / 2 + 4);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;
  return tex;
}

/** The dashboard's header: the FPT mark (the file as it is, sized by height) and the company's name, in the texture's 512-wide units. */
export const DASH_MARK = { x: 24, y: 7, h: 36, logoH: 30 } as const;
/** The texture's scale over those units: the wall display fills a good part of a close-up and is drawn nowhere near its 512 px. */
const DASH_SCALE = 2;

/**
 * A static "ops dashboard" for the wall displays (the "screen" finish, every room's display and laptop). Its header is the company,
 * not the product (review r3-2: the board said "LIVING ENTERPRISE"): the name at once, and the FPT mark as soon as its file has
 * loaded (kept to the left of the name, the slot empty if it never does).
 */
export function makeDashboardTexture(): THREE.CanvasTexture {
  const [c, ctx] = canvas2d(512 * DASH_SCALE, 288 * DASH_SCALE);
  ctx.scale(DASH_SCALE, DASH_SCALE);
  ctx.fillStyle = "#0a1230";
  ctx.fillRect(0, 0, 512, 288);
  ctx.strokeStyle = "rgba(140,170,220,0.18)";
  for (let i = 0; i < 6; i++) { ctx.beginPath(); ctx.moveTo(24, 48 + i * 36); ctx.lineTo(488, 48 + i * 36); ctx.stroke(); }
  const bars = [0.55, 0.7, 0.62, 0.85, 0.78, 0.92, 0.66, 0.74, 0.88, 0.95];
  bars.forEach((h, i) => {
    ctx.fillStyle = i % 3 === 0 ? "#a78bfa" : "#22d3ee";
    const bh = h * 180;
    ctx.fillRect(40 + i * 44, 236 - bh, 26, bh);
  });
  ctx.strokeStyle = "#34d399";
  ctx.lineWidth = 3;
  ctx.beginPath();
  for (let i = 0; i <= 10; i++) ctx.lineTo(40 + i * 44, 170 - Math.sin(i * 0.9) * 40 - i * 6);
  ctx.stroke();
  // The bars peak at y 65: the header's band stands clear of them.
  ctx.fillStyle = "#0a1230";
  ctx.fillRect(0, 0, 512, 50);
  ctx.fillStyle = "#eef4ff";
  ctx.font = `700 30px ${FONT}`;
  ctx.textBaseline = "middle";
  ctx.fillText(t(COMPANY_COPY.name), DASH_MARK.x, DASH_MARK.y + DASH_MARK.h / 2 + 1);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;
  void loadLogoImage(COMPANY_LOGO).then((img) => {
    if (!img) return;
    const w = DASH_MARK.logoH * COMPANY_LOGO.aspect;
    const pad = (DASH_MARK.h - DASH_MARK.logoH) / 2;
    ctx.fillStyle = "#0a1230";
    ctx.fillRect(0, 0, 512, 50);
    ctx.fillStyle = PLATE_WHITE;
    ctx.fillRect(DASH_MARK.x, DASH_MARK.y, w + pad * 2, DASH_MARK.h);
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(img, DASH_MARK.x + pad, DASH_MARK.y + pad, w, DASH_MARK.logoH);
    tex.needsUpdate = true;
  });
  return tex;
}

/** Keys on a keyboard, seen from a metre away: rows of slightly lighter caps on a darker tray. */
export function makeKeyboardTexture(): THREE.CanvasTexture {
  const c = document.createElement("canvas");
  c.width = 512;
  c.height = 170;
  const ctx = c.getContext("2d");
  if (!ctx) throw new Error("makeKeyboardTexture: no 2D canvas");
  ctx.fillStyle = "#7f8491";
  ctx.fillRect(0, 0, c.width, c.height);
  ctx.fillStyle = "#d6d9e0";
  const rows = 5;
  for (let r = 0; r < rows; r++) {
    const y = 8 + r * 31;
    const offset = r % 2 ? 12 : 0;
    for (let x = 8 + offset; x < c.width - 30; x += 33) ctx.fillRect(x, y, 28, 25);
  }
  ctx.fillRect(120, 8 + 4 * 31, 240, 25);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

/** Soft radial falloff (white centre → transparent) for light pools under active workstations. */
export function makeRadialTexture(): THREE.CanvasTexture {
  const [c, ctx] = canvas2d(256, 256);
  const g = ctx.createRadialGradient(128, 128, 0, 128, 128, 128);
  g.addColorStop(0, "rgba(255,255,255,0.9)");
  g.addColorStop(0.35, "rgba(255,255,255,0.35)");
  g.addColorStop(1, "rgba(255,255,255,0)");
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 256, 256);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

/**
 * What a digital colleague's monitor shows: an analytics desktop for AI workers (panels, chart,
 * text lines) or an operations console for automation workers (job table, progress bars). Drawn
 * once, greyscale-ish so the per-state tint colour can multiply it.
 */
export function makeScreenTexture(kind: "ai" | "automation"): THREE.CanvasTexture {
  const [c, ctx] = canvas2d(512, 288);
  ctx.fillStyle = "#0c1430";
  ctx.fillRect(0, 0, 512, 288);
  ctx.fillStyle = "rgba(255,255,255,0.10)";
  ctx.fillRect(0, 0, 512, 26); // title bar
  ctx.fillRect(0, 26, 92, 262); // side nav
  ctx.fillStyle = "rgba(255,255,255,0.22)";
  for (let i = 0; i < 6; i++) ctx.fillRect(14, 48 + i * 30, 56 - (i % 3) * 10, 8);
  ctx.fillStyle = "rgba(255,255,255,0.55)";
  ctx.fillRect(14, 8, 60, 10);
  if (kind === "ai") {
    // Three KPI tiles + a bar chart + a paragraph of text lines.
    for (let i = 0; i < 3; i++) {
      ctx.fillStyle = "rgba(255,255,255,0.08)";
      ctx.fillRect(108 + i * 132, 40, 118, 54);
      ctx.fillStyle = "rgba(255,255,255,0.7)";
      ctx.fillRect(118 + i * 132, 64, 40 + i * 14, 12);
      ctx.fillStyle = "rgba(255,255,255,0.3)";
      ctx.fillRect(118 + i * 132, 48, 70, 7);
    }
    ctx.fillStyle = "rgba(255,255,255,0.08)";
    ctx.fillRect(108, 108, 250, 160);
    const bars = [0.4, 0.62, 0.5, 0.78, 0.7, 0.9, 0.58, 0.82];
    bars.forEach((h, i) => { ctx.fillStyle = i % 3 === 0 ? "rgba(255,255,255,0.85)" : "rgba(255,255,255,0.5)"; ctx.fillRect(122 + i * 29, 258 - h * 130, 18, h * 130); });
    for (let i = 0; i < 9; i++) { ctx.fillStyle = `rgba(255,255,255,${0.18 + (i % 2) * 0.14})`; ctx.fillRect(372, 112 + i * 17, 60 + ((i * 53) % 60), 6); }
  } else {
    // Job table with status cells and progress bars.
    for (let r = 0; r < 9; r++) {
      ctx.fillStyle = r % 2 ? "rgba(255,255,255,0.05)" : "rgba(255,255,255,0.09)";
      ctx.fillRect(104, 40 + r * 26, 396, 22);
      ctx.fillStyle = "rgba(255,255,255,0.45)";
      ctx.fillRect(112, 48 + r * 26, 70 + ((r * 37) % 50), 6);
      ctx.fillStyle = r % 4 === 3 ? "rgba(255,255,255,0.95)" : "rgba(255,255,255,0.55)";
      ctx.fillRect(300, 48 + r * 26, 10, 6);
      ctx.fillStyle = "rgba(255,255,255,0.18)";
      ctx.fillRect(330, 47 + r * 26, 160, 8);
      ctx.fillStyle = "rgba(255,255,255,0.75)";
      ctx.fillRect(330, 47 + r * 26, 160 * (0.25 + ((r * 41) % 70) / 100), 8);
    }
  }
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

/** Wide illuminated sign (8:1) — the product name on the HQ facade during the intro. */
export function makeSignTexture(text: string, color: string): THREE.CanvasTexture {
  const [c, ctx] = canvas2d(2048, 256);
  ctx.clearRect(0, 0, c.width, c.height);
  ctx.font = `600 150px ${FONT}`;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  if ("letterSpacing" in ctx) ctx.letterSpacing = "26px";
  ctx.shadowColor = color;
  ctx.shadowBlur = 28;
  ctx.fillStyle = color;
  ctx.fillText(text.toUpperCase(), c.width / 2, c.height / 2 + 6);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;
  return tex;
}

/** Large-format polished stone: 2×2 tiles (1.2 m each) with hairline joints and faint veining. */
export function makeStoneTexture(): THREE.CanvasTexture {
  const S = 1024;
  const [c, ctx] = canvas2d(S, S);
  let seed = 11;
  const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
  ctx.fillStyle = "#d4d6de";
  ctx.fillRect(0, 0, S, S);
  for (let y = 0; y < 2; y++) {
    for (let x = 0; x < 2; x++) {
      ctx.fillStyle = rnd() > 0.5 ? `rgba(255,255,255,${0.03 + rnd() * 0.08})` : `rgba(40,44,70,${0.03 + rnd() * 0.08})`;
      ctx.fillRect(x * S / 2, y * S / 2, S / 2, S / 2);
    }
  }
  for (let i = 0; i < 70; i++) {
    ctx.strokeStyle = `rgba(${rnd() > 0.6 ? "255,255,255" : "30,34,60"},${0.05 + rnd() * 0.12})`;
    ctx.lineWidth = 0.6 + rnd() * 1.6;
    const x0 = rnd() * S;
    const y0 = rnd() * S;
    ctx.beginPath();
    ctx.moveTo(x0, y0);
    ctx.bezierCurveTo(x0 + rnd() * 300 - 150, y0 + rnd() * 300 - 150, x0 + rnd() * 500 - 250, y0 + rnd() * 500 - 250, x0 + rnd() * 700 - 350, y0 + rnd() * 700 - 350);
    ctx.stroke();
  }
  ctx.fillStyle = "rgba(20,24,44,0.55)";
  for (const k of [0, S / 2]) { ctx.fillRect(k, 0, 2, S); ctx.fillRect(0, k, S, 2); }
  const tex = new THREE.CanvasTexture(c);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;
  return tex;
}

/** Walnut grain (long axis = U), for desks, tables and credenzas: a greige mid walnut (look-2, was #6b4630, read near black in shade). */
export function makeWoodTexture(): THREE.CanvasTexture {
  const W = 1024;
  const H = 256;
  const [c, ctx] = canvas2d(W, H);
  let seed = 29;
  const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
  ctx.fillStyle = "#8d7562";
  ctx.fillRect(0, 0, W, H);
  for (let i = 0; i < 260; i++) {
    const y = rnd() * H;
    ctx.strokeStyle = rnd() > 0.5 ? `rgba(35,20,12,${0.05 + rnd() * 0.18})` : `rgba(170,120,84,${0.03 + rnd() * 0.1})`;
    ctx.lineWidth = 0.5 + rnd() * 2;
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.bezierCurveTo(W * 0.3, y + rnd() * 14 - 7, W * 0.6, y + rnd() * 14 - 7, W, y + rnd() * 10 - 5);
    ctx.stroke();
  }
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;
  return tex;
}

let wood: THREE.MeshStandardMaterial | null = null;
/** Shared walnut material, created on first use (it needs a DOM canvas). look-2: a lighter, greige walnut, so desks read as wood, not crushed red-black. */
export function woodMat(): THREE.MeshStandardMaterial {
  wood ??= new THREE.MeshStandardMaterial({ map: makeWoodTexture(), color: "#ece4dc", roughness: 0.62, metalness: 0, envMapIntensity: 0.8 });
  return wood;
}

const callCache = new Map<string, THREE.CanvasTexture>();

/** A video call on the monitor: the colleague's portrait and name. Text from the data, wrapped to fit. */
export function callTexture(id: string, name: string, look: { skin: string; hair: string; outfit: string }): THREE.CanvasTexture {
  const hit = callCache.get(id);
  if (hit) return hit;
  const [c, ctx] = canvas2d(512, 288);
  const g = ctx.createLinearGradient(0, 0, 0, 288);
  g.addColorStop(0, "#26304f");
  g.addColorStop(1, "#141a30");
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 512, 288);
  ctx.fillStyle = look.outfit;
  ctx.beginPath();
  ctx.ellipse(256, 236, 92, 66, 0, Math.PI, 0);
  ctx.fill();
  ctx.fillStyle = look.skin;
  ctx.fillRect(238, 150, 36, 30);
  ctx.beginPath();
  ctx.ellipse(256, 118, 46, 56, 0, 0, Math.PI * 2);
  ctx.fill();
  ctx.fillStyle = look.hair;
  ctx.beginPath();
  ctx.ellipse(256, 98, 49, 40, 0, Math.PI, 0);
  ctx.fill();
  ctx.fillStyle = "#14161e";
  for (const x of [238, 274]) { ctx.beginPath(); ctx.arc(x, 118, 4, 0, Math.PI * 2); ctx.fill(); }
  ctx.fillStyle = "rgba(8,11,22,0.72)";
  ctx.fillRect(0, 226, 512, 62);
  ctx.fillStyle = "#34d399";
  ctx.beginPath();
  ctx.arc(26, 257, 7, 0, Math.PI * 2);
  ctx.fill();
  ctx.fillStyle = "#eef4ff";
  let size = 28;
  ctx.font = `600 ${size}px ${FONT}`;
  while (size > 15 && ctx.measureText(name).width > 450) { size -= 1; ctx.font = `600 ${size}px ${FONT}`; }
  ctx.textBaseline = "middle";
  ctx.fillText(name, 44, 258);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  callCache.set(id, tex);
  return tex;
}

/** The lit network board: three figures with their labels and an as-of line. All text is passed in. */
export function makeNetworkBoardTexture(rows: { value: string; label: string }[], asOf: string): THREE.CanvasTexture {
  const [c, ctx] = canvas2d(1024, 512);
  const g = ctx.createLinearGradient(0, 0, 0, 512);
  g.addColorStop(0, "#111a36");
  g.addColorStop(1, "#0a1024");
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 1024, 512);
  ctx.textBaseline = "middle";
  rows.forEach((row, i) => {
    const y = 88 + i * 124;
    ctx.fillStyle = "#eef4ff";
    ctx.textAlign = "right";
    ctx.font = `700 92px ${FONT}`;
    ctx.fillText(row.value, 372, y);
    ctx.fillStyle = "#b9c8e6";
    ctx.textAlign = "left";
    let size = 44;
    ctx.font = `500 ${size}px ${FONT}`;
    while (size > 22 && ctx.measureText(row.label).width > 590) { size -= 2; ctx.font = `500 ${size}px ${FONT}`; }
    ctx.fillText(row.label, 406, y + 4);
  });
  ctx.fillStyle = "rgba(140,170,220,0.3)";
  ctx.fillRect(40, 440, 944, 2);
  ctx.fillStyle = "#9fb0d0";
  ctx.textAlign = "left";
  ctx.font = `400 30px ${FONT}`;
  ctx.fillText(asOf, 40, 476);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;
  return tex;
}
