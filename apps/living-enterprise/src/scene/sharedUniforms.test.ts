import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { XRAY_LENSES } from "@/domain/types";
import { PULSE_HEX, SHARED_UNIFORMS, XRAY_NA_HEX, XRAY_SCALE_HEX, XRAY_WARM_HEX, xrayScaleOf } from "./sharedUniforms";

// Read from disk: vitest runs with css: false.
const css = readFileSync(resolve(process.cwd(), "src/styles.css"), "utf8");
const token = (name: string) => css.match(new RegExp(`--color-${name}:\\s*(#[0-9a-f]{6});`, "i"))?.[1]?.toLowerCase();

describe("shared colour tables", () => {
  it("the X-Ray scales equal the CSS tokens, step by step", () => {
    XRAY_SCALE_HEX.forEach((hex, i) => expect(token(`xray-${i + 1}`)).toBe(hex));
    XRAY_WARM_HEX.forEach((hex, i) => expect(token(`xray-warm-${i + 1}`)).toBe(hex));
    expect(token("xray-na")).toBe(XRAY_NA_HEX);
  });

  it("the pulse colours equal the CSS tokens", () => {
    for (const [status, hex] of Object.entries(PULSE_HEX)) expect(token(`pulse-${status}`)).toBe(hex);
  });

  it("the bottleneck lens is warm, every other lens the one hue; N/A is neither", () => {
    for (const lens of XRAY_LENSES) expect(xrayScaleOf(lens)).toBe(lens === "bottleneck" ? XRAY_WARM_HEX : XRAY_SCALE_HEX);
    expect([...XRAY_SCALE_HEX, ...XRAY_WARM_HEX]).not.toContain(XRAY_NA_HEX);
  });
});

describe("shared uniforms", () => {
  it("start at the office's current look: no pulse, no X-Ray, dusk", () => {
    expect(SHARED_UNIFORMS.uPulse.value).toBe(0);
    expect(SHARED_UNIFORMS.uXray.value).toBe(0);
    expect(SHARED_UNIFORMS.uDayHour.value).toBe(17.5);
  });
});
