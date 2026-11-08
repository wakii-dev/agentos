/**
 * Look lane (Stage 6B): the brand signs and the post-FX tiers in a real browser (SwiftShader).
 * - Through the intro, held at fixed times with the DEV hook `window.__livingEnterpriseIntro.hold`:
 *   no page error; the facade carries the pharmacy's current Long Châu logo, loaded; the office
 *   band's outside-only parts (curtain-wall shell, fins, signs) hide once the camera is inside.
 * - The lobby brand wall's logo textures load (`window.__livingEnterpriseLogos`) and are on the wall.
 * - The post-FX tier follows the quality setting (`window.__livingEnterpriseFx`) without errors.
 */
import { expect, test, type Page } from "@playwright/test";

function collectErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error" && !/favicon|404/.test(m.text())) errors.push(`console: ${m.text()}`); });
  return errors;
}

const logos = (page: Page) => page.evaluate(() => window.__livingEnterpriseLogos?.() ?? {});

/** Names of the logo files on meshes called `name` in the scene. */
const logoMeshes = (page: Page, name: string) => page.evaluate((n) => {
  const out: string[] = [];
  window.__livingEnterpriseScene?.traverse((o) => { if (o.name === n && typeof o.userData.logo === "string") out.push(o.userData.logo); });
  return out.sort();
}, name);

/** Whether the object named `name` and all its parents are visible (null when absent). */
const shown = (page: Page, name: string) => page.evaluate((n) => {
  let o = window.__livingEnterpriseScene?.getObjectByName(n) ?? null;
  if (!o) return null;
  for (; o; o = o.parent) if (!o.visible) return false;
  return true;
}, name);

async function boot(page: Page): Promise<void> {
  await page.goto("/office");
  await page.waitForFunction(() => !!window.__livingEnterpriseStore && !!window.__livingEnterpriseIntro && !!window.__livingEnterpriseScene, null, { timeout: 90_000 });
}

test.describe("look", () => {
  test("the intro shows the HQ with the current Long Châu logo, hides the outside once inside, and throws nothing", async ({ page }) => {
    test.setTimeout(240_000);
    const errors = collectErrors(page);
    await boot(page);
    // Inside the ground floor first (the UI ends the intro on a wall clock, and SwiftShader draws ~1 frame a second).
    await page.evaluate(() => { window.__livingEnterpriseIntro!.hold(12.4); const s = window.__livingEnterpriseStore!.getState(); s.setIntro("pending"); });
    await expect.poll(() => page.evaluate(() => window.__livingEnterpriseStore!.getState().intro), { timeout: 30_000 }).toBe("playing");
    await expect.poll(() => shown(page, "intro-office-band"), { timeout: 30_000 }).toBe(false);
    // Back out on the approach: the band, its fins and the signs are there, with the current Long Châu logo loaded.
    await page.evaluate(() => window.__livingEnterpriseIntro!.hold(9.2));
    await expect.poll(() => shown(page, "intro-office-band"), { timeout: 30_000 }).toBe(true);
    // From the approach the ground floor wears the same warm curtain wall as the floors above.
    await expect.poll(() => shown(page, "ground-shell"), { timeout: 30_000 }).toBe(true);
    await expect.poll(async () => (await logos(page))["brand/longchau-on-dark.png"], { timeout: 60_000 }).toBe("loaded");
    await expect.poll(() => logoMeshes(page, "facade-logo"), { timeout: 60_000 }).toEqual(["brand/fptshop-on-dark.png", "brand/longchau-on-dark.png"]);
    await page.evaluate(() => window.__livingEnterpriseIntro!.hold(null));
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setIntro("done"));
    await expect.poll(() => page.evaluate(() => window.__livingEnterpriseStore!.getState().intro)).toBe("done");
    await expect.poll(() => page.evaluate(() => !window.__livingEnterpriseScene!.getObjectByName("intro-exterior")), { timeout: 30_000 }).toBe(true);
    expect(errors).toEqual([]);
  });

  test("the brand wall's logos load and are on the wall", async ({ page }) => {
    test.setTimeout(180_000);
    const errors = collectErrors(page);
    await boot(page);
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setIntro("done"));
    const wall = ["brand/fptshop-on-light.png", "brand/longchau-on-dark.png", "brand/longchau-vaccine-on-light.png"];
    await expect.poll(async () => { const l = await logos(page); return wall.map((f) => l[f]); }, { timeout: 60_000 }).toEqual(["loaded", "loaded", "loaded"]);
    await expect.poll(() => logoMeshes(page, "brand-wall-logo"), { timeout: 60_000 }).toEqual(wall);
    expect(Object.entries(await logos(page)).filter(([, s]) => s === "failed")).toEqual([]);
    expect(errors).toEqual([]);
  });

  test("the sun's shadow frames the floor in view, and follows it", async ({ page }) => {
    test.setTimeout(180_000);
    const errors = collectErrors(page);
    await boot(page);
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setIntro("done"));
    const sun = () => page.evaluate(() => window.__livingEnterpriseSun?.() ?? null);
    // The default view is a floor (PRESET_FLOOR); the shadow box is that storey, centred half a floor up.
    const FLOOR_H = 4.6;
    await expect.poll(async () => (await sun())?.focus ?? null, { timeout: 30_000 }).not.toBeNull();
    const first = (await sun())!;
    expect(first.targetY).toBeCloseTo(first.focus! * FLOOR_H + FLOOR_H / 2, 3);
    for (const [preset, floor] of [["floor-0", 0], ["floor-1", 1]] as const) {
      await page.evaluate((p) => window.__livingEnterpriseStore!.getState().setCameraPreset(p), preset);
      await expect.poll(async () => (await sun())?.focus, { timeout: 30_000 }).toBe(floor);
      expect((await sun())!.targetY).toBeCloseTo(floor * FLOOR_H + FLOOR_H / 2, 3);
    }
    // The tower in section: the whole tower.
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setCameraPreset("tower-section"));
    await expect.poll(async () => (await sun())?.focus, { timeout: 30_000 }).toBeNull();
    expect(errors).toEqual([]);
  });

  test("the post-FX tier follows the quality setting without errors", async ({ page }) => {
    test.setTimeout(180_000);
    const errors = collectErrors(page);
    await boot(page);
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setIntro("done"));
    const fx = () => page.evaluate(() => window.__livingEnterpriseFx?.tier ?? null);
    for (const [q, tier] of [["high", "full"], ["balanced", "lite"], ["low", "off"], ["high", "full"]] as const) {
      await page.evaluate((x) => window.__livingEnterpriseStore!.getState().setQuality(x), q);
      await expect.poll(fx, { timeout: 30_000 }).toBe(tier);
      await page.waitForTimeout(800);
    }
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setQuality("auto"));
    expect(await page.evaluate(() => window.__livingEnterpriseFx?.tone)).toBe("neutral");
    // AO runs at half resolution on the full tier (n8ao's half-res target rebuilt for current three).
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setQuality("high"));
    await expect.poll(() => page.evaluate(() => window.__livingEnterpriseFx?.aoHalfRes ?? null), { timeout: 30_000 }).toBe(true);
    await page.waitForTimeout(1500);
    expect(errors).toEqual([]);
  });

  test("floor shadows are noise-free, the grade has its toe, and the skyline is stepped and veiled by distance", async ({ page }) => {
    test.setTimeout(180_000);
    const errors = collectErrors(page);
    await boot(page);
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setIntro("done"));
    expect(await page.evaluate(() => window.__livingEnterpriseFx?.toe ?? 0)).toBeGreaterThan(0);
    // Every compiled program that samples a shadow map does so with the fixed, noise-free taps (Lighting.smoothShadowChunk).
    const shadowPrograms = () => page.evaluate(() => {
      const gl = window.__livingEnterpriseGL!;
      const ctx = gl.getContext();
      const out = { shadowed: 0, smooth: 0 };
      for (const p of (gl.info.programs ?? []) as unknown as { fragmentShader: WebGLShader }[]) {
        const src = ctx.getShaderSource(p.fragmentShader) ?? "";
        if (!src.includes("float getShadow( sampler2DShadow")) continue;
        out.shadowed++;
        if (src.includes("le:smooth-pcf") && !/getShadow\( sampler2DShadow[\s\S]*?interleavedGradientNoise\( gl_FragCoord[\s\S]*?#elif defined\( SHADOWMAP_TYPE_VSM/.test(src)) out.smooth++;
      }
      return out;
    });
    await expect.poll(async () => (await shadowPrograms()).shadowed, { timeout: 60_000 }).toBeGreaterThan(0);
    const s = await shadowPrograms();
    expect(s.smooth).toBe(s.shadowed);
    // The city: instanced rings carrying each building's look, with setback towers and plant rooms, under aerial perspective.
    const city = await page.evaluate(() => {
      const rings: { kinds: number[]; air: number }[] = [];
      window.__livingEnterpriseScene!.getObjectByName("world-backdrop")?.traverse((o) => {
        const m = o as import("three").InstancedMesh;
        if (!m.isInstancedMesh || !m.instanceColor) return;
        const kinds = new Set<number>();
        for (let i = 0; i < m.count; i++) kinds.add(Math.round(m.instanceColor.getZ(i) * 2));
        const u = (m.material as import("three").ShaderMaterial).uniforms;
        rings.push({ kinds: [...kinds].sort(), air: u?.uAirDist?.value ?? 0 });
      });
      return rings;
    });
    expect(city.length).toBeGreaterThanOrEqual(5);
    for (const r of city) { expect(r.kinds).toEqual([0, 1, 2]); expect(r.air).toBeGreaterThan(0); }
    expect(errors).toEqual([]);
  });
});
