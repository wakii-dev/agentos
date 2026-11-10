/**
 * Gate 6B e2e (scene.spec.ts "work packets…", flaky): on the GPU lane the performance monitor switched
 * the render tier from full to degraded in the middle of a handoff beat. The "off" post-FX tier drew the
 * scene straight to the screen, so three recompiled every material in view (its program depends on the
 * output: renderer tone mapping and sRGB for the screen, neither for a render target): 75 -> 127
 * programs, ~4 s of main-thread stalls, and the sender's name tag came up after the test had stopped
 * waiting. Every tier must now draw the scene to the same kind of output, so a tier change never
 * changes a scene material's program. Checked with three's own program cache key.
 */
import { describe, expect, it } from "vitest";
import * as THREE from "three";
import { WebGLPrograms } from "three/src/renderers/webgl/WebGLPrograms.js";
import { DEFAULT_TOE, FX_TONE, filmToe, fxPipeline, fxTier, rendererToneMapping, sceneOutput, type FxTier } from "./EffectsTier";

const TIERS: FxTier[] = ["full", "lite", "off", "smooth"];

/** three's program cache key for `material` on a mesh, with the renderer drawing to `out`. */
function programKey(material: THREE.Material, out: ReturnType<typeof sceneOutput>): string {
  const target = out.target === "screen" ? null : new THREE.WebGLRenderTarget(4, 4);
  const renderer = {
    getRenderTarget: () => target,
    toneMapping: out.toneMapping,
    outputColorSpace: THREE.SRGBColorSpace,
    shadowMap: { enabled: true, type: THREE.PCFShadowMap },
    state: { buffers: { depth: { getReversed: () => false } } },
  };
  const capabilities = { precision: "highp", logarithmicDepthBuffer: false, getMaxPrecision: (p: string) => p, maxBones: 1024, vertexTextures: true };
  const programs = new (WebGLPrograms as unknown as new (...a: unknown[]) => { getParameters(...a: unknown[]): Record<string, unknown>; getProgramCacheKey(p: unknown): string })(
    renderer, { get: () => null }, { has: () => false }, capabilities, {}, { numPlanes: 0, numIntersection: 0 },
  );
  // One shadowed sun and a hemisphere fill, as the stage's rig (Lighting.tsx).
  const lights = {
    sun: [], directional: [{}], point: [], spot: [], spotLightMap: [], rectArea: [], hemi: [{}],
    sunShadowMap: [], directionalShadowMap: [{}], pointShadowMap: [], spotShadowMap: [], numSpotLightShadowsWithMaps: 0, numLightProbes: 0,
  };
  const scene = new THREE.Scene();
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(), material);
  const params = programs.getParameters(material, lights, [{}], scene, mesh, []);
  target?.dispose();
  return programs.getProgramCacheKey(params);
}

const MATERIALS = () => [new THREE.MeshStandardMaterial(), new THREE.MeshBasicMaterial(), new THREE.MeshPhysicalMaterial({ transmission: 0.5 })];

describe("a render-tier change never recompiles the scene's materials", () => {
  it("every tier, the degraded path included, draws the scene into the composer's frame buffer", () => {
    for (const degraded of [false, true]) for (const quality of ["auto", "smooth", "high", "balanced", "low"] as const) for (const bloom of [true, false]) {
      const tier = fxTier({ bloom, quality, degraded });
      expect(sceneOutput(fxPipeline(tier), rendererToneMapping(FX_TONE)), `${quality}${degraded ? " degraded" : ""}${bloom ? "" : " no bloom"} -> ${tier}`)
        .toEqual({ target: "frame-buffer", toneMapping: THREE.NoToneMapping, colorSpace: THREE.LinearSRGBColorSpace });
    }
  });

  it("gives every scene material the same three program on full, lite, off and smooth (switching into or out of Smooth recompiles nothing)", () => {
    for (const make of [0, 1, 2]) {
      const keys = TIERS.map((t) => programKey(MATERIALS()[make], sceneOutput(fxPipeline(t), rendererToneMapping(FX_TONE))));
      expect(new Set(keys).size, `${MATERIALS()[make].type}: one program across ${TIERS.join("/")}`).toBe(1);
    }
  });

  it("is a real check: drawing to the screen instead would change the program (what the old off tier did)", () => {
    const m = new THREE.MeshStandardMaterial();
    const composer = programKey(m, sceneOutput({ composer: true }, rendererToneMapping(FX_TONE)));
    const screen = programKey(m, sceneOutput({ composer: false }, rendererToneMapping(FX_TONE)));
    expect(screen).not.toBe(composer);
  });

  it("keeps the tier's own look: off is tone mapping only, with SMAA edges; full and lite keep bloom, vignette, SMAA; AO on full only", () => {
    expect(fxPipeline("off")).toMatchObject({ ao: false, bloom: false, vignette: false, smaa: true, multisampling: 0 });
    expect(fxPipeline("full")).toMatchObject({ ao: true, bloom: true, vignette: true, smaa: true, multisampling: 0 });
    expect(fxPipeline("lite")).toMatchObject({ ao: false, bloom: true, vignette: true, smaa: true, multisampling: 0 });
  });

  it("Smooth is its own fixed tier: no multisampling, AO or bloom, FXAA for edges, whatever the bloom switch or the monitor says", () => {
    for (const degraded of [false, true]) for (const bloom of [true, false]) expect(fxTier({ bloom, quality: "smooth", degraded })).toBe("smooth");
    expect(fxPipeline("smooth")).toEqual({ composer: true, multisampling: 0, ao: false, bloom: false, vignette: true, smaa: false, fxaa: true });
    for (const t of ["full", "lite", "off"] as const) expect(fxPipeline(t).fxaa).toBe(false);
  });
});

describe("the grade: neutral tone mapping with a film toe", () => {
  it("ships a toe, and the toe keeps black and white, never reverses, and deepens the shade more than the light", () => {
    expect(DEFAULT_TOE).toBeGreaterThan(0);
    expect(filmToe(0, DEFAULT_TOE)).toBe(0);
    expect(filmToe(1, DEFAULT_TOE)).toBeCloseTo(1, 12);
    let prev = -1;
    for (let x = 0; x <= 1.0001; x += 0.01) { const y = filmToe(x, DEFAULT_TOE); expect(y).toBeGreaterThan(prev); expect(y).toBeLessThanOrEqual(x + 1e-12); prev = y; }
    // Shade (display 0.15) loses a clear share, the sunlit side (0.8) almost nothing.
    expect(filmToe(0.15, DEFAULT_TOE) / 0.15).toBeLessThan(0.8);
    expect(filmToe(0.8, DEFAULT_TOE) / 0.8).toBeGreaterThan(0.95);
    expect(filmToe(0.4, 0)).toBe(0.4);
  });
});

describe("Two futures (R-26): the split keeps the grade and drops what reads one camera", () => {
  for (const tier of TIERS) {
    it(`${tier}: no AO and no bloom while split, every other pass as the tier has it, still through the composer`, () => {
      const one = fxPipeline(tier);
      const split = fxPipeline(tier, true);
      expect(split).toEqual({ ...one, ao: false, bloom: false });
      expect(split.composer).toBe(true);
      expect(sceneOutput(split, THREE.NoToneMapping)).toEqual(sceneOutput(one, THREE.NoToneMapping));
    });
  }
});
