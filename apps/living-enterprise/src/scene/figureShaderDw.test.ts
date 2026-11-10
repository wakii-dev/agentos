// @vitest-environment node
/**
 * The uniform's rules that can be read without drawing it (r3-2 review; what it looks like is e2e/led-figures.spec.ts).
 * LED colour is status only (owner design sheet 2026-11-08), so nothing else on the figure may read as one.
 */
import * as THREE from "three";
import { describe, expect, it } from "vitest";
import { DW_UNIFORM } from "./figureLook";
import { DW_GLSL, DW_LED_CAP } from "./figureShaderDw";

const hsl = (hex: string) => new THREE.Color(hex).getHSL({ h: 0, s: 0, l: 0 }, THREE.SRGBColorSpace);

describe("nothing but the LEDs reads as an LED", () => {
  it("the lanyard is a neutral with no hue of its own, darker than the jacket", () => {
    expect(hsl(DW_UNIFORM.lanyard).s).toBeLessThan(0.05);
    expect(hsl(DW_UNIFORM.lanyard).l).toBeLessThan(hsl(DW_UNIFORM.jacket).l - 0.2);
  });

  it("the only status colour in the paint is the LED's own: the lanyard's card band comes from the same neutral uniform", () => {
    expect(DW_GLSL).toContain("c = mix(c, uLanyard, cardBand)");
  });
});

describe("the uniform reads as tailoring", () => {
  it("the trousers are a mid-grey, neither black nor the jacket's own shade", () => {
    const l = hsl(DW_UNIFORM.trousers).l;
    expect(l).toBeGreaterThan(0.3);
    expect(l).toBeLessThan(hsl(DW_UNIFORM.jacket).l - 0.1);
    expect(hsl(DW_UNIFORM.trousers).s).toBeLessThan(0.1);
  });

  it("wears no armband and no dark cuff: the role is a patch on the shoulder", () => {
    expect(DW_GLSL).not.toMatch(/armband|float band\b/);
    expect(DW_GLSL).toContain("patchMask");
    expect(DW_GLSL).not.toMatch(/c = mix\(c, uShirt, cuff\)/);
  });
});

describe("where the LEDs carry the status across the floor", () => {
  it("the arm lines use the fine line at every range, in their light, channel, spill and core", () => {
    for (const fn of ["ledFine(armD", "ledFineSurround(armD", "ledFineHalo(armD", "ledFineCore(armD"]) expect(DW_GLSL).toContain(fn);
    expect(DW_GLSL).not.toMatch(/led(Line|Surround|Halo|Core)\(armD/);
  });

  it("the compact places' caps stay inside their part of the uniform", () => {
    // The collar is 68 mm tall, the back about 400 mm wide: a strip and a line, not a patch that fills them.
    expect(2 * DW_LED_CAP.collar).toBeLessThanOrEqual(0.68 * 0.068);
    expect(2 * DW_LED_CAP.back).toBeLessThanOrEqual(0.15 * 0.4);
  });
});
