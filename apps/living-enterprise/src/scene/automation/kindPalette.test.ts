// @vitest-environment node
/**
 * KINDS (owner 2026-11-08): in the panels (chips, the legend) the three kinds are told apart by colour, and no
 * kind colour can be mistaken for a status. Approved: AI teal, automation violet, people a warm neutral; each kind
 * at CIEDE2000 >= 20 from every status colour, in every theme. Every block of styles.css that sets colour tokens is
 * checked, so a second theme (a light one) is held to the same distance the day it lands. On the 3D figures the
 * kind is not a colour any more (owner design sheet 2026-11-08: shoulder icon and badge; the LEDs are the status,
 * humanDigital.test.ts; the desks neither, WorkstationScreens.tsx); KIND_HEX is checked here for what in 3D still
 * uses it: the work packets (packets/PacketLayer.tsx) and the AI's holo panel (HoloStatus.tsx).
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { KIND_HEX, STATE_HEX } from "@/ui/labels";

// Vitest runs from the app root (vite.config.ts `test`).
const CSS = readFileSync(resolve(process.cwd(), "src/styles.css"), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
const KINDS = ["ai", "automation", "human"] as const;
const STATUSES = ["ok", "warn", "err", "info", "idle", "offline"] as const;

/**
 * Every block that sets `--color-*` hex tokens at its own level, by its selector; a later block overrides
 * the base `@theme`. Brace-depth scan: `@theme` holds nested `@keyframes`, and a light theme may sit in
 * `@media` or `@layer`.
 */
function themes(css: string): { selector: string; hex: Record<string, string> }[] {
  const out: { selector: string; hex: Record<string, string> }[] = [];
  const stack: { selector: string; text: string }[] = [];
  let last = 0;
  for (let i = 0; i < css.length; i++) {
    const ch = css[i];
    if (ch === "{") {
      const before = css.slice(last, i);
      const head = before.slice(Math.max(before.lastIndexOf(";"), before.lastIndexOf("}")) + 1);
      if (stack.length) stack[stack.length - 1].text += before.slice(0, before.length - head.length);
      stack.push({ selector: head.trim(), text: "" });
      last = i + 1;
    } else if (ch === "}") {
      const block = stack.pop();
      if (!block) continue;
      block.text += css.slice(last, i);
      last = i + 1;
      const hex: Record<string, string> = {};
      for (const [, name, value] of block.text.matchAll(/--color-([a-z0-9-]+)\s*:\s*(#[0-9a-fA-F]{6})\b/g)) hex[name] = value.toLowerCase();
      if (Object.keys(hex).length) out.push({ selector: block.selector, hex });
    }
  }
  return out;
}

const lin = (c: number) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
const rgb = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
/** CIELAB (D65) of an sRGB hex. */
function lab(hex: string): [number, number, number] {
  const [r, g, b] = rgb(hex).map(lin);
  const f = (t: number) => (t > 216 / 24389 ? Math.cbrt(t) : (24389 / 27 * t + 16) / 116);
  const x = f((0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047), y = f(0.2126 * r + 0.7152 * g + 0.0722 * b), z = f((0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883);
  return [116 * y - 16, 500 * (x - y), 200 * (y - z)];
}
const relLum = (hex: string) => { const [r, g, b] = rgb(hex).map(lin); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
const contrast = (a: string, b: string) => { const [x, y] = [relLum(a), relLum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
const over = (fg: string, bg: string, alpha: number) => `#${rgb(fg).map((c, i) => Math.round((c * alpha + rgb(bg)[i] * (1 - alpha)) * 255).toString(16).padStart(2, "0")).join("")}`;
/** Lightness, chroma and hue angle (degrees, 0..360) in CIELAB. */
function lch(hex: string): { L: number; C: number; h: number } {
  const [L, a, b] = lab(hex);
  const h = (Math.atan2(b, a) * 180) / Math.PI;
  return { L, C: Math.hypot(a, b), h: h < 0 ? h + 360 : h };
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

/**
 * The approved hue of each kind, as CIELAB hue-angle bands: teal and cyan sit at about 180–235°, violet at
 * 280–330° (past it is pink, then the error red at ~16°), a warm neutral is a red-orange-yellow hue (30–100°)
 * with little chroma. Lightness keeps every kind readable as text on the dark panels.
 */
const LOOK: Record<(typeof KINDS)[number], { h: [number, number]; C: [number, number]; L: [number, number] }> = {
  ai: { h: [180, 235], C: [25, 200], L: [60, 100] },
  automation: { h: [280, 330], C: [40, 200], L: [55, 100] },
  human: { h: [30, 100], C: [4, 25], L: [70, 100] },
};

/** What is wrong with one theme's colours: a kind off its hue, or a kind too near a status or another kind. */
function problems(hex: Record<string, string>): { look: string[]; close: string[] } {
  const look: string[] = [];
  const close: string[] = [];
  for (const k of KINDS) {
    const c = lch(hex[k]);
    for (const [axis, [lo, hi]] of Object.entries(LOOK[k]) as [keyof typeof c, [number, number]][]) {
      if (c[axis] < lo || c[axis] > hi) look.push(`${k} ${hex[k]}: ${axis} ${c[axis].toFixed(1)} outside ${lo}..${hi}`);
    }
    for (const s of STATUSES) { const d = deltaE(hex[k], hex[`status-${s}`]); if (d < 20) close.push(`${k} ${hex[k]} vs status-${s} ${hex[`status-${s}`]}: ${d.toFixed(1)}`); }
    for (const k2 of KINDS) { const d = deltaE(hex[k], hex[k2]); if (k < k2 && d < 20) close.push(`${k} vs ${k2}: ${d.toFixed(1)}`); }
  }
  return { look, close };
}

/** Each theme that touches a kind or status colour, with the base theme's values under its own. */
function themedPalettes(css: string): { selector: string; hex: Record<string, string> }[] {
  const all = themes(css);
  const base = all.find((t) => t.selector === "@theme")?.hex ?? {};
  return all.filter((t) => KINDS.some((k) => t.hex[k]) || STATUSES.some((s) => t.hex[`status-${s}`])).map((t) => ({ selector: t.selector, hex: { ...base, ...t.hex } }));
}

describe("the kind palette, every theme", () => {
  const base = themes(CSS).find((t) => t.selector === "@theme");

  it("has the base theme, with every kind and status colour", () => {
    expect(base, "styles.css has an @theme block of colour tokens").toBeDefined();
    expect([...KINDS, ...STATUSES.map((s) => `status-${s}`)].filter((name) => !base!.hex[name])).toEqual([]);
  });

  for (const theme of themedPalettes(CSS)) {
    it(`${theme.selector}: AI is teal, automation violet, people a warm neutral`, () => {
      expect(problems(theme.hex).look).toEqual([]);
    });
    it(`${theme.selector}: every kind is at CIEDE2000 >= 20 from every status colour and from the other kinds`, () => {
      expect(problems(theme.hex).close).toEqual([]);
    });
  }

  // The app has one theme today (html { color-scheme: dark }). A light theme in any wrapper is found and held
  // to the same rules: here one whose info blue is the AI teal and whose people colour is a saturated orange.
  it("finds a second theme in @media or a selector, over the base, and flags it", () => {
    const light = `${CSS}\n@media (prefers-color-scheme: light) { :root { --color-status-info: #5ce1f0; } }\n[data-theme="light"] { --color-human: #fb923c; }`;
    const found = themedPalettes(light);
    expect(found.map((t) => t.selector)).toEqual(["@theme", ":root", '[data-theme="light"]']);
    expect(problems(found[1].hex).close.some((p) => p.startsWith("ai #5ce1f0 vs status-info"))).toBe(true);
    expect(problems(found[2].hex).look.some((p) => p.startsWith("human #fb923c: C"))).toBe(true);
  });
});

describe("the kind palette as chip text", () => {
  it("is one palette: the 3D kind colours are the CSS tokens", () => {
    const base = themes(CSS).find((t) => t.selector === "@theme")!.hex;
    expect(KIND_HEX.ai.toLowerCase()).toBe(base.ai);
    expect(KIND_HEX.automation.toLowerCase()).toBe(base.automation);
  });

  it("reads on its own soft chip over the panel at WCAG AA (4.5:1)", () => {
    const base = themes(CSS).find((t) => t.selector === "@theme")!.hex;
    for (const k of KINDS) expect(contrast(base[k], over(base[k], base["card-solid"], 0.14)), k).toBeGreaterThanOrEqual(4.5);
  });
});

describe("the kind palette in 3D", () => {
  it("lights AI teal and automation violet, never at a state's colour (the 3D has one look, not a theme)", () => {
    const off: string[] = [];
    for (const k of ["ai", "automation"] as const) {
      const c = lch(KIND_HEX[k]);
      if (c.h < LOOK[k].h[0] || c.h > LOOK[k].h[1]) off.push(`KIND_HEX.${k} hue ${c.h.toFixed(1)}`);
      for (const [st, s] of Object.entries(STATE_HEX)) { const d = deltaE(KIND_HEX[k], s); if (d < 20) off.push(`KIND_HEX.${k} vs STATE_HEX.${st}: ${d.toFixed(1)}`); }
    }
    expect(off).toEqual([]);
  });
});

// Self-check of the measure, so a broken formula cannot pass everything.
describe("the colour measure", () => {
  it("is zero for one colour, symmetric, and ranks a near pair below a far one", () => {
    expect(deltaE("#5ce1f0", "#5ce1f0")).toBe(0);
    expect(deltaE("#5ce1f0", "#e879f9")).toBeCloseTo(deltaE("#e879f9", "#5ce1f0"), 6);
    expect(deltaE("#34d399", "#36d59b")).toBeLessThan(2);
    expect(deltaE("#000000", "#ffffff")).toBeCloseTo(100, 0);
  });
});
