import * as THREE from "three";
import { describe, expect, it } from "vitest";
import { FLOOR_HEIGHT, floorY } from "@/engine/levels";
import { RIG, STABLE_CHECKS, SUN_DIR, SUN_SHADOW_RADIUS, THREE_SHADOW_CHUNK as shadowChunkSource, casterSignature, fitShadow, nextFreeze, shadowBox, smoothShadowChunk, type FreezeState } from "./Lighting";

/** The box's corners in the fitted shadow camera's clip space: all inside [-1, 1]. */
function clipCorners(box: ReturnType<typeof shadowBox>) {
  const fit = fitShadow(SUN_DIR, box);
  const cam = new THREE.OrthographicCamera(fit.left, fit.right, fit.top, fit.bottom, fit.near, fit.far);
  cam.position.copy(fit.position);
  cam.lookAt(fit.target);
  cam.updateMatrixWorld();
  cam.updateProjectionMatrix();
  const out: THREE.Vector3[] = [];
  for (let i = 0; i < 8; i++) out.push(new THREE.Vector3(i & 1 ? box.max[0] : box.min[0], i & 2 ? box.max[1] : box.min[1], i & 4 ? box.max[2] : box.min[2]).project(cam));
  return { fit, out };
}

describe("lighting rig", () => {
  it("frames the floor in focus, not the ground floor (the default view is floor 2)", () => {
    for (const f of [0, 1, 2] as const) {
      const b = shadowBox(f);
      expect(b.min[1]).toBeCloseTo(floorY(f) - 0.2, 6);
      expect(b.max[1]).toBeCloseTo(floorY(f) + FLOOR_HEIGHT + 0.2, 6);
      expect(fitShadow(SUN_DIR, b).target.y).toBeCloseTo(floorY(f) + FLOOR_HEIGHT / 2, 6);
    }
    // The whole tower (section, intro) covers every floor.
    expect(shadowBox(null).max[1]).toBeGreaterThan(floorY(2) + FLOOR_HEIGHT);
  });

  it("fits the shadow camera tightly: every corner inside, touching the edges", () => {
    const { out } = clipCorners(shadowBox(2));
    for (const p of out) for (const c of [p.x, p.y, p.z]) expect(Math.abs(c)).toBeLessThanOrEqual(1 + 1e-6);
    // Tight: the extreme corners reach the frustum's sides.
    expect(Math.max(...out.map((p) => p.x))).toBeCloseTo(1, 4);
    expect(Math.min(...out.map((p) => p.y))).toBeCloseTo(-1, 4);
  });

  it("is a low, warm sunset sun from the back facade (the sky's sunset is at -z)", () => {
    const elevation = THREE.MathUtils.radToDeg(Math.asin(SUN_DIR.y));
    expect(elevation).toBeGreaterThan(10);
    expect(elevation).toBeLessThan(25);
    expect(SUN_DIR.z).toBeLessThan(0);
  });

  it("freezes the shadow map only after the casters held still, and un-freezes on any change", () => {
    let s: FreezeState = { signature: NaN, stable: 0, frozen: false };
    s = nextFreeze(s, 10);
    for (let i = 0; i < STABLE_CHECKS - 1; i++) { s = nextFreeze(s, 10); expect(s.frozen).toBe(false); }
    s = nextFreeze(s, 10);
    expect(s.frozen).toBe(true);
    s = nextFreeze(s, 10.5);
    expect(s.frozen).toBe(false);
  });

  it("sees a caster move, hide or animate in its signature", () => {
    const root = new THREE.Group();
    const a = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshBasicMaterial());
    a.castShadow = true;
    const b = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshBasicMaterial());
    root.add(a, b);
    root.updateMatrixWorld(true);
    const s0 = casterSignature(root);
    expect(casterSignature(root)).toBe(s0);
    // A non-caster moving does not count.
    b.position.x = 3; root.updateMatrixWorld(true);
    expect(casterSignature(root)).toBe(s0);
    a.position.x = 0.01; root.updateMatrixWorld(true);
    const s1 = casterSignature(root);
    expect(s1).not.toBe(s0);
    a.visible = false;
    expect(casterSignature(root)).not.toBe(s1);
  });

  /** The PCF getShadow() body of a shadow chunk (the sampler2DShadow variant). */
  const pcfBody = (src: string) => src.slice(src.indexOf("float getShadow( sampler2DShadow"), src.indexOf("#elif defined( SHADOWMAP_TYPE_VSM )"));

  it("samples the sun's shadow without per-pixel noise (the floor dither of the Gate 6B review)", () => {
    // Premise: three's own PCF rotates its taps by interleaved gradient noise per pixel.
    expect(pcfBody(shadowChunkSource)).toContain("interleavedGradientNoise( gl_FragCoord.xy )");
    const smooth = pcfBody(smoothShadowChunk(shadowChunkSource));
    expect(smooth).toContain("le:smooth-pcf");
    expect(smooth).not.toContain("interleavedGradientNoise");
    // Four fixed taps, each a hardware 2x2 compare, spaced under one texel apart along any axis so their ramps join.
    const taps = [...smooth.matchAll(/vec2\( (-?[\d.]+), (-?[\d.]+) \) \* k/g)].map((m) => [Number(m[1]), Number(m[2])]);
    expect(taps).toHaveLength(4);
    const k = SUN_SHADOW_RADIUS * 0.5;
    for (const axis of [0, 1]) {
      const at = taps.map((t) => t[axis] * k).sort((p, q) => p - q);
      for (let i = 1; i < at.length; i++) expect(at[i] - at[i - 1]).toBeLessThanOrEqual(1);
    }
    // Applied at import, before any material compiles; point-light shadows keep three's own code.
    expect(THREE.ShaderChunk.shadowmap_pars_fragment).toContain("le:smooth-pcf");
    expect(THREE.ShaderChunk.shadowmap_pars_fragment).toContain("getPointShadow");
  });

  it("keeps the sun the key: the fills together stay well under it, so the shade side of a room has depth", () => {
    expect(RIG.hemi + RIG.front + RIG.env).toBeLessThan(RIG.sun / 2.5);
  });
});
