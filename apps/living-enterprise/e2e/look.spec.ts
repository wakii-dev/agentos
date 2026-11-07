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
    expect(errors).toEqual([]);
  });
});
