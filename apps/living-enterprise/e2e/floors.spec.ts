/**
 * Floor integrity in a real browser (owner, 2026-11-08: "tầng nào ra tầng đó, không được lỗi"): at the
 * default view, each floor preset, the tower in section and walking on each floor, every tagged object of
 * the live scene lies inside its own storey, nothing of a hidden floor is drawn, a shell floor draws only
 * its shell, and every mesh under the building and desk roots belongs to a tagged object. Runs the DEV
 * hook `window.__le_floorCheck` (src/scene/building/floorIntegrity.ts). Untagged meshes elsewhere in the
 * scene are logged (other slices own them), not failed.
 */
import { expect, test, type Page } from "@playwright/test";
import type { FloorCheck } from "../src/scene/building/floorIntegrity";
import { enter } from "./helpers/shell";

const check = (page: Page) => page.evaluate(() => JSON.parse(JSON.stringify(window.__le_floorCheck!())) as FloorCheck);

/** Two more rendered frames after a change of view (the floor view and the meshes follow on the next render). */
async function frames(page: Page, n = 3): Promise<void> {
  await page.evaluate((k) => new Promise<void>((done) => { let i = 0; const step = () => (++i >= k ? done() : requestAnimationFrame(step)); requestAnimationFrame(step); }), n);
}

async function expectClean(page: Page, label: string): Promise<void> {
  await frames(page);
  const r = await check(page);
  console.log(`${label}: ${r.entries} tagged entries, focus ${r.view.focus}; unowned elsewhere: ${r.unowned.length ? r.unowned.join(", ") : "none"}`);
  expect(r.entries, `${label}: the check saw the building`).toBeGreaterThan(3);
  expect(r.violations, label).toEqual([]);
}

test("every object sits on, and shows with, its own floor in every view", async ({ page }) => {
  // SwiftShader under parallel load: eight views, three walk-ins (each a fly and a floor change).
  test.setTimeout(600_000);
  await enter(page, "/office", { display: "lead" });
  await page.evaluate(() => window.__livingEnterpriseStore!.getState().setAutoPilot(false));
  await page.waitForFunction(() => !!window.__le_floorCheck, null, { timeout: 60_000 });
  for (const preset of ["executive-overview", "floor-0", "floor-1", "floor-2", "tower-section"]) {
    // Insist until the preset holds: a rig still settling from the last one can hand back the overview once.
    await expect.poll(() => page.evaluate((p) => {
      const s = window.__livingEnterpriseStore!.getState();
      if (s.camera.preset !== p) s.setCameraPreset(p as never);
      return window.__livingEnterpriseStore!.getState().camera.preset;
    }, preset), { timeout: 30_000 }).toBe(preset);
    await expectClean(page, preset);
  }
  for (const floor of [0, 1, 2] as const) {
    await page.evaluate(() => { const w = window.__le_walkStore!.getState(); if (w.phase !== "idle") w.exit(); });
    await expect.poll(() => page.evaluate(() => window.__le_walkStore!.getState().phase), { timeout: 90_000 }).toBe("idle");
    await page.evaluate((f) => window.__le_walkStore!.getState().enter(f), floor);
    await expect.poll(() => page.evaluate(() => window.__le_walkStore!.getState().phase), { timeout: 90_000 }).toBe("walking");
    await expectClean(page, `walking on floor ${floor}`);
  }
});
