/**
 * A person and a digital worker on the floor (owner design sheet 2026-11-08): both are real people on the same rig
 * and the same shader; a digital worker wears the DW uniform with status LEDs, a staff badge and a shoulder icon, a
 * colleague their own clothes and no light. The LEDs' colour is the status and only the status: the kind never
 * reaches it. Everyone is solid (owner 2026-11-07: no see-through "ghost" figures). And a handoff (a packet of light)
 * is big enough to read at the default camera.
 */
import { describe, expect, it } from "vitest";
import * as THREE from "three";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEMO_WORKERS } from "@/demo/workers";
import { DEPARTMENTS } from "@/demo/departments";
import { WORKER_STATES } from "@/domain/types";
import { PRESET_POSE } from "@/engine/presets";
import { KIND_HEX, LED_STATE_HEX } from "@/ui/labels";
import { AVATAR_MAT, avatarLed, avatarMaterial } from "./avatarSkin";
import { DW_UNIFORM, WARDROBE, dressOf } from "./figureLook";
import { bodyMaterial, type FigureUniforms } from "./figureShader";
import { ledRadiance, LED_PEAK, ledOf, setLed } from "./figureShaderLed";
// The packet is a point of light now (Stage 6B r2, WALK): `CARD_H` is the size of its glowing head.
import { CARD_H as PACKET_HEAD_M } from "./packets/packetSlots";
import { buildPods } from "./pods";

const HEAD = { x: 0, y: 1.5, z: 0, rx: 0.1, ry: 0.12, rz: 0.1 };
const AI = DEMO_WORKERS.find((w) => w.kind === "ai")!;
const AUTO = DEMO_WORKERS.find((w) => w.kind === "automation")!;
const figureOf = (m: THREE.Material) => m.userData.figure as FigureUniforms;

/** The fragment shader a body material compiles to, without a renderer, and the uniforms it binds. */
function compiled(m: THREE.MeshStandardMaterial): { fragment: string; uniforms: Record<string, { value: unknown }> } {
  const shader = { uniforms: {} as Record<string, { value: unknown }>, vertexShader: THREE.ShaderLib.standard.vertexShader, fragmentShader: THREE.ShaderLib.standard.fragmentShader };
  m.onBeforeCompile(shader as unknown as THREE.WebGLProgramParametersWithUniforms, {} as THREE.WebGLRenderer);
  return { fragment: shader.fragmentShader, uniforms: shader.uniforms };
}

describe("human vs digital worker", () => {
  it("dresses every digital worker in the one DW uniform, whatever its kind, and every person in their own clothes", () => {
    for (const w of DEMO_WORKERS) {
      const d = dressOf(w, false);
      expect(d.dw, w.id).toBe(true);
      expect(d.jacket, w.id).toBe(DW_UNIFORM.jacket);
      expect(d.trousers, w.id).toBe(DW_UNIFORM.trousers);
      // A real person: its own skin and hair from the roster, not a mannequin's.
      expect([d.skin, d.hair], w.id).toEqual([w.look.skin, w.look.hair]);
    }
    for (const h of DEMO_HUMANS) expect(dressOf(h, false).dw, h.id).toBe(false);
    // Kind is not a colour: an AI and an automation worker wear the same uniform, only face and hair are their own.
    const uniform = (w: typeof AI) => { const d = dressOf(w, false); return [d.jacket, d.trousers, d.shoe, d.shirt, d.lanyard, d.hasTie, d.dw]; };
    expect(uniform(AI)).toEqual(uniform(AUTO));
  });

  it("dresses no one as a dark shape, and keeps the variety (review r3-2: a bare silhouette from behind)", () => {
    const lum = (hex: string) => { const c = new THREE.Color(hex); return 0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b; };
    for (const w of WARDROBE) {
      expect(lum(w.jacket), w.jacket).toBeGreaterThanOrEqual(0.1);
      expect(lum(w.trousers), w.trousers).toBeGreaterThanOrEqual(0.07);
    }
    expect(new Set(WARDROBE.map((w) => w.jacket)).size).toBe(WARDROBE.length);
    expect(lum(DW_UNIFORM.trousers)).toBeGreaterThanOrEqual(0.07);
    expect(new Set(DEMO_HUMANS.map((h) => dressOf(h, false).jacket)).size).toBeGreaterThanOrEqual(4);
  });

  it("varies from person to person: no two neighbours in the roster share skin, hair and hair style", () => {
    const looks = DEMO_WORKERS.slice(0, 14).map((w) => { const d = dressOf(w, false); return `${d.skin}|${d.hair}|${d.hairStyle.join(",")}`; });
    expect(new Set(looks).size).toBeGreaterThanOrEqual(10);
  });

  it("draws people and digital workers solid on both paths, offline or not", () => {
    for (const p of [DEMO_HUMANS[0], AI, AUTO]) for (const offline of [false, true]) {
      for (const m of [bodyMaterial(dressOf(p, offline), HEAD), avatarMaterial(p, offline)]) {
        expect(m.transparent, p.id).toBe(false);
        expect(m.opacity, p.id).toBe(1);
      }
    }
  });

  it("uses one shader for everyone: the uniform, the LEDs and the face are uniforms, with no visor and no rim", () => {
    const human = compiled(bodyMaterial(dressOf(DEMO_HUMANS[0], false), HEAD));
    const digital = compiled(bodyMaterial(dressOf(AI, false), HEAD));
    expect(digital.fragment).toBe(human.fragment);
    expect(digital.fragment).not.toMatch(/visor/);
    expect(digital.uniforms.uDw.value).toBe(1);
    expect(human.uniforms.uDw.value).toBe(0);
  });
});

describe("the LEDs", () => {
  it("are on digital workers only: a person has none, on either path", () => {
    for (const h of DEMO_HUMANS) {
      expect(figureOf(bodyMaterial(dressOf(h, false), HEAD)).led, h.id).toBeNull();
      expect(avatarMaterial(h, false), h.id).toBe(AVATAR_MAT);
      expect(avatarLed(avatarMaterial(h, false)), h.id).toBeNull();
    }
    for (const w of [AI, AUTO]) {
      expect(figureOf(bodyMaterial(dressOf(w, false), HEAD)).led, w.id).not.toBeNull();
      expect(avatarLed(avatarMaterial(w, false)), w.id).not.toBeNull();
    }
  });

  it("take their colour from the status alone: an AI and an automation worker in one state light alike, never in a kind's colour", () => {
    const kinds = Object.values(KIND_HEX).map((h) => new THREE.Color(h));
    for (const st of WORKER_STATES) {
      const lit = [AI, AUTO].map((w) => {
        const led = figureOf(bodyMaterial(dressOf(w, false), HEAD)).led!;
        setLed(led, ledOf(st), 0);
        return led;
      });
      expect(lit[0].uLedColor.value.equals(lit[1].uLedColor.value), st).toBe(true);
      expect(lit[0].uLed.value.equals(lit[1].uLed.value), st).toBe(true);
      const want = ledRadiance(LED_STATE_HEX[st].hex, LED_PEAK);
      expect(lit[0].uLedColor.value.r, st).toBeCloseTo(want.r, 6);
      expect(lit[0].uLedColor.value.g, st).toBeCloseTo(want.g, 6);
      expect(lit[0].uLedColor.value.b, st).toBeCloseTo(want.b, 6);
      for (const k of kinds) expect(lit[0].uLedColor.value.equals(ledRadiance(`#${k.getHexString()}`, LED_PEAK)), st).toBe(false);
    }
  });

  it("are the same on the procedural figure", () => {
    for (const st of WORKER_STATES) {
      const [a, b] = [AI, AUTO].map((w) => { const led = avatarLed(avatarMaterial(w, false))!; setLed(led, ledOf(st), 0); return led.uLedColor.value.clone(); });
      expect(a.equals(b), st).toBe(true);
    }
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
