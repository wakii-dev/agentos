/**
 * Round 3, S7 + S8 (the deterministic part): a person and a digital worker differ in what they are
 * made of on both render paths (warm natural colours vs a dark tailored suit with the kind's colour in
 * its piping, tie and lit ID; both opaque since Stage 6B), not only in a chip; and a handoff (a packet of
 * light) is big enough to read at the default camera. Polish after Gate 6B: on the rig, a digital worker
 * is a finished character with a person's face, not a visored mannequin, and no two look alike.
 */
import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import * as THREE from "three";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEMO_WORKERS } from "@/demo/workers";
import { DEPARTMENTS } from "@/demo/departments";
import { PRESET_POSE } from "@/engine/presets";
import { KIND_HEX, STATE_HEX } from "@/ui/labels";
import { staysAtStation } from "./automation/station";
import { stationMaterial } from "./automation/stationGeometry";
import { AVATAR_HOLO_MAT, AVATAR_MAT } from "./avatarSkin";
import { dressOf } from "./figureLook";
import { bodyMaterial } from "./figureShader";
// The packet is a point of light now (Stage 6B r2, WALK): `CARD_H` is the size of its glowing head.
import { CARD_H as PACKET_HEAD_M } from "./packets/packetSlots";
import { buildPods } from "./pods";

const HEAD = { x: 0, y: 1.5, z: 0, rx: 0.1, ry: 0.12, rz: 0.1 };

describe("human vs digital worker", () => {
  it("dresses people in their own colours and every digital worker in its kind's colour", () => {
    for (const h of DEMO_HUMANS) expect(dressOf(h, false).accent, h.id).toBeNull();
    for (const w of DEMO_WORKERS) expect(dressOf(w, false).accent, w.id).toBe(KIND_HEX[w.kind]);
  });

  // Owner 2026-11-07 (Stage 6B): no see-through "ghost" figures. Everyone is solid; a digital worker is
  // told apart by its kind colour, rim glow and visor, not by letting the room show through it.
  it("draws people and digital workers solid on the rigged path", () => {
    const human = bodyMaterial(dressOf(DEMO_HUMANS[0], false), HEAD);
    const digital = bodyMaterial(dressOf(DEMO_WORKERS[0], false), HEAD);
    for (const m of [human, digital]) {
      expect(m.transparent).toBe(false);
      expect(m.opacity).toBe(1);
    }
  });

  it("does the same on the software-renderer fallback figures", () => {
    expect(AVATAR_MAT.transparent).toBe(false);
    expect(AVATAR_HOLO_MAT.transparent).toBe(false);
    expect(AVATAR_HOLO_MAT.opacity).toBe(1);
  });
});

const luminance = (hex: string) => { const c = new THREE.Color(hex); return 0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b; };

/** The fragment shader a body material compiles to, without a renderer. */
function bodyFragment(m: THREE.MeshStandardMaterial): string {
  const shader = { uniforms: {}, vertexShader: THREE.ShaderLib.standard.vertexShader, fragmentShader: THREE.ShaderLib.standard.fragmentShader };
  m.onBeforeCompile(shader as unknown as THREE.WebGLProgramParametersWithUniforms, {} as THREE.WebGLRenderer);
  return shader.fragmentShader;
}

// Gate 6B blind review: "uniform shiny green mannequins with visors". Same rig, no new assets.
describe("a digital worker on the rig", () => {
  it("has a person's matte skin tone, a shade cooler, never a graphite or pale bulb of a head", () => {
    // Their own skin tone from the roster, a shade more even: never far from it, never grey.
    for (const w of DEMO_WORKERS) {
      const skin = new THREE.Color(dressOf(w, false).skin);
      expect(Math.abs(luminance(dressOf(w, false).skin) - luminance(w.look.skin)), w.id).toBeLessThan(0.1);
      expect(luminance(dressOf(w, false).skin), w.id).toBeGreaterThan(0.2);
      expect(skin.r, w.id).toBeGreaterThan(skin.b * 1.15);
    }
  });

  it("wears a dark suit of its own outfit colour, while every colleague's jacket is warm", () => {
    for (const w of DEMO_WORKERS) expect(luminance(dressOf(w, false).jacket), w.id).toBeLessThan(0.08);
    for (const h of DEMO_HUMANS) { const j = new THREE.Color(dressOf(h, false).jacket); expect(j.r, h.id).toBeGreaterThanOrEqual(j.b); }
  });

  it("varies from person to person: suits, shirts, with and without a tie", () => {
    for (const kind of ["ai", "automation"] as const) {
      const mine = DEMO_WORKERS.filter((w) => w.kind === kind).map((w) => dressOf(w, false));
      expect(new Set(mine.map((d) => d.jacket)).size, kind).toBeGreaterThanOrEqual(3);
      expect(new Set(mine.map((d) => d.shirt)).size, kind).toBeGreaterThanOrEqual(2);
      expect(new Set(mine.map((d) => d.hasTie)).size, kind).toBe(2);
    }
  });

  it("carries the kind's light only in what it wears: no rim glow, no visor over the face", () => {
    const digital = bodyFragment(bodyMaterial(dressOf(DEMO_WORKERS[0], false), HEAD));
    const human = bodyFragment(bodyMaterial(dressOf(DEMO_HUMANS[0], false), HEAD));
    // The same shader for both; a view-dependent accent term was the rim that read as shiny green.
    expect(digital).toBe(human);
    expect(digital).not.toMatch(/uAccent[^;]*vViewPosition/);
    expect(digital).not.toMatch(/visor/);
    expect(dressOf(DEMO_WORKERS[0], false).lanyard).not.toBeNull();
  });
});

describe("packet light at the default camera", () => {
  it("is at least 6 px thick between any two pods at 1440×900", () => {
    const pose = PRESET_POSE["executive-overview"];
    const cam = new THREE.PerspectiveCamera(48, 1440 / 900, 0.25, 12000);
    cam.position.set(...pose.position);
    cam.lookAt(new THREE.Vector3(...pose.target));
    cam.updateMatrixWorld();
    const pods = buildPods([...DEMO_WORKERS, ...DEMO_HUMANS], DEPARTMENTS);
    const thin: string[] = [];
    for (const a of pods) for (const b of pods) {
      // The arc's middle, the furthest a stream gets from its two ends: lifted over the heads.
      const mid = new THREE.Vector3((a.rect.x + b.rect.x) / 2, 2.8, (a.rect.z + b.rect.z) / 2);
      const dist = cam.position.distanceTo(mid);
      const px = (PACKET_HEAD_M / (2 * dist * Math.tan(THREE.MathUtils.degToRad(24)))) * 900;
      if (px < 6) thin.push(`${a.id}>${b.id}: ${px.toFixed(1)} px`);
    }
    expect(thin).toEqual([]);
  });
});

// ── KINDS (owner 2026-11-08): AI worker, automation worker and person told apart at a glance ──────────
// Vitest runs from the app root (vite.config.ts `test`).
const CSS = readFileSync(resolve(process.cwd(), "src/styles.css"), "utf8");
const token = (name: string): string => {
  const m = new RegExp(`--color-${name}:\\s*(#[0-9a-fA-F]{6})`).exec(CSS);
  if (!m) throw new Error(`styles.css has no --color-${name}`);
  return m[1].toLowerCase();
};
const lin = (c: number) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
const rgb = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
function lab(hex: string): [number, number, number] {
  const [r, g, b] = rgb(hex).map(lin);
  const f = (t: number) => (t > 216 / 24389 ? Math.cbrt(t) : (24389 / 27 * t + 16) / 116);
  const x = f((0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047), y = f(0.2126 * r + 0.7152 * g + 0.0722 * b), z = f((0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883);
  return [116 * y - 16, 500 * (x - y), 200 * (y - z)];
}
/** CIEDE2000 colour difference. */
function deltaE(h1: string, h2: string): number {
  const [L1, a1, b1] = lab(h1), [L2, a2, b2] = lab(h2), rad = Math.PI / 180;
  const Cb = (Math.hypot(a1, b1) + Math.hypot(a2, b2)) / 2;
  const G = 0.5 * (1 - Math.sqrt(Cb ** 7 / (Cb ** 7 + 25 ** 7)));
  const ap1 = a1 * (1 + G), ap2 = a2 * (1 + G), C1 = Math.hypot(ap1, b1), C2 = Math.hypot(ap2, b2);
  const hue = (b: number, a: number) => { const v = Math.atan2(b, a) / rad; return v < 0 ? v + 360 : v; };
  const h1p = hue(b1, ap1), h2p = hue(b2, ap2);
  let dh = h2p - h1p; if (Math.abs(dh) > 180) dh -= 360 * Math.sign(dh);
  const dH = 2 * Math.sqrt(C1 * C2) * Math.sin((dh / 2) * rad);
  const Lb = (L1 + L2) / 2, Cp = (C1 + C2) / 2;
  let hb = (h1p + h2p) / 2; if (Math.abs(h1p - h2p) > 180) hb += 180;
  const T = 1 - 0.17 * Math.cos((hb - 30) * rad) + 0.24 * Math.cos(2 * hb * rad) + 0.32 * Math.cos((3 * hb + 6) * rad) - 0.2 * Math.cos((4 * hb - 63) * rad);
  const SL = 1 + 0.015 * (Lb - 50) ** 2 / Math.sqrt(20 + (Lb - 50) ** 2), SC = 1 + 0.045 * Cp, SH = 1 + 0.015 * Cp * T;
  const RT = -2 * Math.sqrt(Cp ** 7 / (Cp ** 7 + 25 ** 7)) * Math.sin(60 * Math.exp(-(((hb - 275) / 25) ** 2)) * rad);
  return Math.sqrt(((L2 - L1) / SL) ** 2 + ((C2 - C1) / SC) ** 2 + (dH / SH) ** 2 + RT * ((C2 - C1) / SC) * (dH / SH));
}
const relLum = (hex: string) => { const [r, g, b] = rgb(hex).map(lin); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
const contrast = (a: string, b: string) => { const [x, y] = [relLum(a), relLum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
const over = (fg: string, bg: string, alpha: number) => `#${rgb(fg).map((c, i) => Math.round((c * alpha + rgb(bg)[i] * (1 - alpha)) * 255).toString(16).padStart(2, "0")).join("")}`;

describe("the kind palette (one colour per kind, never a status colour)", () => {
  const kinds = { ai: token("ai"), automation: token("automation"), human: token("human") };
  const statuses = [...["ok", "warn", "err", "info", "idle", "offline"].map((s) => ({ name: `status-${s}`, hex: token(`status-${s}`) })), ...Object.entries(STATE_HEX).map(([s, hex]) => ({ name: `STATE_HEX.${s}`, hex }))];

  it("is one palette: the 3D kind colours are the CSS tokens", () => {
    expect(KIND_HEX.ai.toLowerCase()).toBe(kinds.ai);
    expect(KIND_HEX.automation.toLowerCase()).toBe(kinds.automation);
  });

  it("keeps every kind at CIEDE2000 >= 20 from every status colour and from the other kinds", () => {
    const close: string[] = [];
    for (const [k, hex] of Object.entries(kinds)) {
      for (const s of statuses) if (deltaE(hex, s.hex) < 20) close.push(`${k} ${hex} vs ${s.name} ${s.hex}: ${deltaE(hex, s.hex).toFixed(1)}`);
      for (const [k2, hex2] of Object.entries(kinds)) if (k < k2 && deltaE(hex, hex2) < 20) close.push(`${k} vs ${k2}: ${deltaE(hex, hex2).toFixed(1)}`);
    }
    expect(close).toEqual([]);
  });

  it("reads as chip text: each kind on its own soft chip over the panel at WCAG AA (4.5:1)", () => {
    const panel = token("card-solid");
    for (const [k, hex] of Object.entries(kinds)) expect(contrast(hex, over(hex, panel, 0.14)), k).toBeGreaterThanOrEqual(4.5);
  });

  it("puts only automation workers in stations, which never leave them, drawn solid", () => {
    for (const w of DEMO_WORKERS) expect(staysAtStation(w), w.id).toBe(w.kind === "automation");
    for (const h of DEMO_HUMANS) expect(staysAtStation(h), h.id).toBe(false);
    expect(stationMaterial().transparent).toBe(false);
    expect(stationMaterial().opacity).toBe(1);
  });
});
