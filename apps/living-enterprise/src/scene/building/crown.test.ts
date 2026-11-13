// @vitest-environment node
/** The crown light (T-14 ↔ R-23): inside the top storey, reads the company's beat through the shared uniform. */
import { describe, expect, it } from "vitest";
import * as THREE from "three";
import { CEILING_CLEAR } from "@/engine/levels";
import { SHARED_UNIFORMS } from "../sharedUniforms";
import { CROWN_PEAK, CROWN_REST, crownGeometry, crownMaterial } from "./crown";
import { HALF_D, HALF_W, SECTION_Z } from "./plan";

describe("crown", () => {
  it("runs along the head of the curtain wall, inside the storey and the plate, stopping at the section line", () => {
    for (const front of [HALF_D, SECTION_Z]) {
      const box = crownGeometry(front).boundingBox!;
      expect(box.max.y).toBeLessThanOrEqual(CEILING_CLEAR);
      expect(box.min.y).toBeGreaterThan(CEILING_CLEAR - 0.3);
      expect(box.min.x).toBeGreaterThanOrEqual(-HALF_W);
      expect(box.max.x).toBeLessThanOrEqual(HALF_W);
      expect(box.max.z).toBeLessThanOrEqual(front);
    }
  });

  it("beats with SHARED_UNIFORMS.uPulse: the object itself, not a copy, and one shared material", () => {
    const m = crownMaterial();
    expect(crownMaterial()).toBe(m);
    const shader = { uniforms: {} as Record<string, unknown>, fragmentShader: "void main(){\n#include <dithering_fragment>\n}", vertexShader: "" };
    m.onBeforeCompile(shader as unknown as THREE.WebGLProgramParametersWithUniforms, {} as THREE.WebGLRenderer);
    expect(shader.uniforms.uPulse).toBe(SHARED_UNIFORMS.uPulse);
    expect(shader.uniforms.uXray).toBe(SHARED_UNIFORMS.uXray);
    expect(shader.fragmentShader).toContain("uPulse");
    expect(CROWN_REST).toBeLessThan(CROWN_PEAK);
    expect(m.toneMapped).toBe(false);
  });
});
