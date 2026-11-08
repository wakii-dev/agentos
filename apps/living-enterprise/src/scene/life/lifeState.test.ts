// @vitest-environment node
import { beforeEach, describe, expect, it } from "vitest";
import * as THREE from "three";
import { DUSK_HOUR, DUSK_LOOK, daylight } from "@/engine/daylight";
import { RIG } from "../Lighting";
import { FOG, SKY_MAT, applySkyLook } from "../WorldBackdrop";
import { applyCityLook, facadeMaterial, groundMaterial, officeGlassMaterial, tunedCount } from "../cityMaterial";
import { SHARED_UNIFORMS } from "../sharedUniforms";
import { CALM_MIN, LIFE, easeHour, easeShare, resetLife } from "./lifeState";

describe("the dusk look is today's look: the hero view at 16:30 does not change (spec R-22)", () => {
  it("the lights equal Lighting's RIG", () => {
    expect(DUSK_LOOK.sunIntensity).toBe(RIG.sun);
    expect(DUSK_LOOK.hemiIntensity).toBe(RIG.hemi);
    expect(DUSK_LOOK.frontIntensity).toBe(RIG.front);
    expect(DUSK_LOOK.envIntensity).toBe(RIG.env);
  });
  it("the sky equals the sky shader's own colours and the fog is the world's fog", () => {
    const u = SKY_MAT.uniforms;
    expect(`#${u.top.value.getHexString()}`).toBe(DUSK_LOOK.skyTop);
    expect(`#${u.mid.value.getHexString()}`).toBe(DUSK_LOOK.skyMid);
    expect(`#${u.horizon.value.getHexString()}`).toBe(DUSK_LOOK.skyHorizon);
    expect(`#${u.glow.value.getHexString()}`).toBe(DUSK_LOOK.skyGlow);
    expect(u.glowK.value).toBe(DUSK_LOOK.glowStrength);
    expect(u.stars.value).toBe(DUSK_LOOK.stars);
    expect(FOG).toBe(DUSK_LOOK.fog);
  });
  it("the shared hour uniform starts at dusk", () => {
    expect(SHARED_UNIFORMS.uDayHour.value).toBe(DUSK_HOUR);
    expect(daylight(DUSK_HOUR)).toBe(DUSK_LOOK);
  });
  it("writing the dusk look changes no uniform of a facade, the office glass or the ground", () => {
    const facade = facadeMaterial({ litRatio: 0.26, haze: "#8a6a86" });
    const tower = facadeMaterial({ litRatio: 0.4, hero: true });
    const glass = officeGlassMaterial({ baseY: 0, floorHeight: 4, floors: 3, slab: 0.3 });
    const ground = groundMaterial(-62);
    const snapshot = (m: THREE.ShaderMaterial) => JSON.stringify(Object.entries(m.uniforms).filter(([k]) => /Sky|Lit|Haze/.test(k)).map(([k, v]) => [k, v.value instanceof THREE.Color ? v.value.getHex() : v.value]));
    const before = [facade, tower, glass, ground].map(snapshot);
    applyCityLook(DUSK_LOOK);
    expect([facade, tower, glass, ground].map(snapshot)).toEqual(before);
    for (const m of [facade, tower, glass, ground]) m.dispose();
  });
});

describe("the look reaches the city and the sky", () => {
  it("at night the windows light up, the glass mirrors a dark sky and the haze darkens; at noon few windows are lit", () => {
    const facade = facadeMaterial({ litRatio: 0.26, haze: "#8a6a86" });
    const base = facade.uniforms.uLitRatio.value as number;
    applyCityLook(daylight(23));
    expect(facade.uniforms.uLitRatio.value).toBeGreaterThan(base);
    expect((facade.uniforms.uSkyHigh.value as THREE.Color).getHexString()).toBe(daylight(23).glassHigh.slice(1));
    expect((facade.uniforms.uHaze.value as THREE.Color).r).toBeLessThan(new THREE.Color("#8a6a86").r);
    applyCityLook(daylight(12));
    expect(facade.uniforms.uLitRatio.value).toBeLessThan(base);
    applyCityLook(DUSK_LOOK);
    expect(facade.uniforms.uLitRatio.value).toBeCloseTo(base, 12);
    facade.dispose();
  });
  it("a disposed material leaves the registry", () => {
    const n = tunedCount();
    const m = facadeMaterial();
    expect(tunedCount()).toBe(n + 1);
    m.dispose();
    expect(tunedCount()).toBe(n);
  });
  it("the sky follows the look: palette, glow, stars, fog; and puts the dusk look back exactly", () => {
    const scene = new THREE.Scene();
    scene.fog = new THREE.Fog(FOG, 750, 9000);
    applySkyLook(scene, daylight(0));
    expect(`#${SKY_MAT.uniforms.top.value.getHexString()}`).toBe(daylight(0).skyTop);
    expect(SKY_MAT.uniforms.stars.value).toBeGreaterThan(1);
    expect(scene.fog.color.getHexString()).toBe(daylight(0).fog.slice(1));
    applySkyLook(scene, daylight(12));
    expect(SKY_MAT.uniforms.stars.value).toBe(0);
    applySkyLook(scene, DUSK_LOOK);
    expect(`#${SKY_MAT.uniforms.top.value.getHexString()}`).toBe(DUSK_LOOK.skyTop);
    expect(scene.fog.color.getHexString()).toBe(FOG.slice(1));
  });
});

describe("easeHour / easeShare", () => {
  it("goes the short way round the dial", () => {
    expect(easeHour(23, 1, 0.5)).toBeCloseTo(0, 9); // 23 → 1 is two hours forward, not 22 back
    expect(easeHour(1, 23, 0.5)).toBeCloseTo(0, 9);
    expect(easeHour(8, 12, 0.25)).toBeCloseTo(9, 9);
    expect(easeHour(12, 8, 0.25)).toBeCloseTo(11, 9);
  });
  it("snaps within a minute of the clock, and when the share is 1 (reduced motion)", () => {
    expect(easeHour(10, 10 + 1 / 120, 0.1)).toBe(10 + 1 / 120);
    expect(easeHour(3, 17, 1)).toBe(17);
  });
  it("settles: repeated steps reach the target and stay inside 0..24", () => {
    let h = 22;
    for (let i = 0; i < 400; i++) { h = easeHour(h, 6, easeShare(1 / 60, 0.7)); expect(h).toBeGreaterThanOrEqual(0); expect(h).toBeLessThan(24); }
    expect(h).toBe(6);
  });
  it("easeShare is frame-rate independent: two half steps equal one whole", () => {
    const one = easeShare(1 / 30, 0.7);
    const two = 1 - (1 - easeShare(1 / 60, 0.7)) ** 2;
    expect(two).toBeCloseTo(one, 12);
    expect(easeShare(0, 0.7)).toBe(0);
    expect(easeShare(1, 0)).toBe(1);
  });
});

describe("LIFE", () => {
  beforeEach(resetLife);
  it("starts at the usual look and the calm limit is a dimming, not darkness", () => {
    expect(LIFE).toMatchObject({ look: DUSK_LOOK, hour: DUSK_HOUR, calm: 1, quiet: false, pulses: null, version: 0 });
    expect(CALM_MIN).toBeGreaterThan(0.3);
    expect(CALM_MIN).toBeLessThan(1);
  });
});
