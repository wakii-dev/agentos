// @vitest-environment node
/**
 * The LED colours (owner design sheet 2026-11-08): one map, total over WorkerState, status only. Green online and
 * ready, blue processing, yellow waiting for approval, red error, dim white resting; purple (updating capabilities)
 * is defined for the design and never shown, since no state of the data means it.
 */
import { describe, expect, it } from "vitest";
import * as THREE from "three";
import { WORKER_STATES } from "@/domain/types";
import { KIND_HEX, LED_HEX, LED_STATE_HEX } from "./labels";

describe("LED_STATE_HEX", () => {
  it("is total over WorkerState and maps every state to one of the LED colours", () => {
    expect(Object.keys(LED_STATE_HEX).sort()).toEqual([...WORKER_STATES].sort());
    for (const st of WORKER_STATES) expect(LED_STATE_HEX[st].hex, st).toBe(LED_HEX[LED_STATE_HEX[st].status]);
  });

  it("follows the design: idle and completed green, working and collaborating blue, waiting yellow, failed red, offline dim white", () => {
    expect(Object.fromEntries(WORKER_STATES.map((st) => [st, LED_STATE_HEX[st].status]))).toEqual({
      IDLE: "online", COMPLETED: "online", WORKING: "processing", COLLABORATING: "processing", WAITING_APPROVAL: "approval", FAILED: "error", OFFLINE: "resting",
    });
  });

  it("never shows purple: no state means updating capabilities", () => {
    expect(LED_HEX.updating).toBeDefined();
    expect(WORKER_STATES.filter((st) => LED_STATE_HEX[st].status === "updating" || LED_STATE_HEX[st].hex === LED_HEX.updating)).toEqual([]);
  });

  it("is a clear hue per status, never a kind's colour: green, blue, yellow, red, purple, and a near-white", () => {
    const hsl = (hex: string) => { const o = { h: 0, s: 0, l: 0 }; new THREE.Color(hex).getHSL(o, THREE.SRGBColorSpace); return { h: o.h * 360, s: o.s, l: o.l }; };
    const band: Record<string, [number, number]> = { online: [110, 150], processing: [205, 232], approval: [38, 55], error: [-10, 8], updating: [255, 280] };
    for (const [status, [lo, hi]] of Object.entries(band)) {
      const c = hsl(LED_HEX[status as keyof typeof LED_HEX]);
      const h = c.h > 180 && lo < 0 ? c.h - 360 : c.h;
      expect(h, status).toBeGreaterThanOrEqual(lo);
      expect(h, status).toBeLessThanOrEqual(hi);
      expect(c.s, status).toBeGreaterThan(0.7);
    }
    expect(hsl(LED_HEX.resting).s * hsl(LED_HEX.resting).l < 0.3 || hsl(LED_HEX.resting).l > 0.9).toBe(true);
    for (const st of WORKER_STATES) expect(Object.values(KIND_HEX), st).not.toContain(LED_STATE_HEX[st].hex);
  });

  it("keeps the colours apart in hue, so each status reads at a glance", () => {
    const hue = (hex: string) => { const hsl = { h: 0, s: 0, l: 0 }; new THREE.Color(hex).getHSL(hsl, THREE.SRGBColorSpace); return hsl.h * 360; };
    const shown = [LED_HEX.online, LED_HEX.processing, LED_HEX.approval, LED_HEX.error, LED_HEX.updating];
    for (let i = 0; i < shown.length; i++) for (let j = i + 1; j < shown.length; j++) {
      const d = Math.abs(hue(shown[i]) - hue(shown[j]));
      expect(Math.min(d, 360 - d), `${shown[i]} vs ${shown[j]}`).toBeGreaterThan(25);
    }
  });
});
