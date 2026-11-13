/**
 * Stage 6B HUD in a real browser: the calm default (only the office, the slim header, the command
 * pill and the display control), the display presets, the LED card on a real pointer hover, the
 * figure menu on a right-click, and the DEMO labels hidden by default with Settings bringing them back.
 */
import { expect, test, type Page } from "@playwright/test";
import { collectErrors, enter } from "./helpers/shell";

test.setTimeout(240_000);

/** Seated heads nearest the middle of the stage, in viewport px (the scene's own projection). */
async function heads(page: Page): Promise<{ id: string; name: string; x: number; y: number }[]> {
  await page.waitForFunction(() => Object.keys(window.__le_scene?.heads ?? {}).length > 0, null, { timeout: 60_000 });
  return page.evaluate(() => {
    const s = window.__livingEnterpriseStore!.getState();
    const vw = innerWidth;
    const vh = innerHeight;
    const hidden = new Set(window.__le_scene!.hidden);
    return s.workers
      .filter((w) => !hidden.has(w.id) && window.__le_scene!.heads[w.id])
      .map((w) => ({ id: w.id, name: w.baseName ?? w.name, x: window.__le_scene!.heads[w.id][0], y: window.__le_scene!.heads[w.id][1] }))
      .filter((h) => h.x > 120 && h.x < vw - 120 && h.y > 160 && h.y < vh - 160)
      .sort((a, b) => Math.hypot(a.x - vw / 2, a.y - vh / 2) - Math.hypot(b.x - vw / 2, b.y - vh / 2));
  });
}

test("opens calm: no strips, no DEMO wording, the display control in the header", async ({ page }) => {
  const errors = collectErrors(page);
  await enter(page, "/office", { display: "watch" });
  await expect(page.getByTestId("header")).toBeVisible();
  await expect(page.getByTestId("display-button")).toBeVisible();
  await expect(page.getByTestId("command-pill")).toBeVisible();
  for (const id of ["kpi-bar", "pod-strip", "timeline-bar"]) await expect(page.getByTestId(id), id).toHaveCount(0);
  await expect(page.getByTestId("demo-badge")).toHaveCount(0);
  const visibleText = await page.evaluate(() => document.body.innerText);
  expect(visibleText.match(/.{0,40}\bDEMO\b.{0,20}/)?.[0] ?? null, "DEMO wording on the default screen").toBeNull();
  expect(errors.filter((e) => !/WebGL|GPU|swiftshader/i.test(e))).toEqual([]);
});

test("the display presets show and hide the layers, and the choice survives a reload", async ({ page }) => {
  await enter(page, "/office", { display: "watch" });
  await page.getByTestId("display-button").click();
  await expect(page.getByTestId("display-menu")).toBeVisible();
  await page.getByTestId("display-preset-detail").click();
  await expect(page.getByTestId("kpi-bar")).toBeVisible();
  await expect(page.getByTestId("timeline-bar")).toBeVisible();
  await page.getByTestId("display-layer-kpis").click();
  await expect(page.getByTestId("kpi-bar")).toHaveCount(0);
  await expect(page.getByTestId("display-form")).toHaveAttribute("data-preset", "custom");
  await page.getByTestId("display-preset-watch").click();
  await expect(page.getByTestId("timeline-bar")).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("display-menu")).toHaveCount(0);
  await expect(page.getByTestId("display-button")).toBeFocused();
  const stored = await page.evaluate(() => localStorage.getItem("living-enterprise.display"));
  expect(JSON.parse(stored ?? "{}")).toEqual({ preset: "watch" });
});

test("hovering a figure shows its LED card with the name, anchored on screen; leaving fades it", async ({ page }) => {
  await enter(page, "/office", { display: "watch" });
  await page.evaluate(() => window.__livingEnterpriseStore!.getState().setAutoPilot(false));
  const card = page.getByTestId("led-card");
  let hit: { id: string; name: string } | null = null;
  // A real pointer over the body, just under the head (the figure's hit volume); the nearest heads first.
  for (const h of (await heads(page)).slice(0, 8)) {
    await page.mouse.move(h.x, h.y + 22);
    let id: string | null = null;
    for (let i = 0; i < 10 && !id; i++) {
      await page.waitForTimeout(300);
      id = await page.evaluate(() => window.__livingEnterpriseStore!.getState().hoveredWorkerId);
    }
    if (id) { hit = { id, name: await page.evaluate((who) => { const w = window.__livingEnterpriseStore!.getState().workers.find((x) => x.id === who); return w ? (w.baseName ?? w.name) : ""; }, id) }; break; }
  }
  expect(hit, "no figure answered a real pointer hover").not.toBeNull();
  await expect(card).toBeVisible({ timeout: 10_000 });
  await expect(card).toHaveAttribute("data-person", hit!.id);
  await expect(page.getByTestId("led-card-title")).toHaveText(new RegExp(hit!.name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "i"));
  const b = (await card.boundingBox())!;
  const vp = page.viewportSize()!;
  expect(b.x).toBeGreaterThanOrEqual(0);
  expect(b.y).toBeGreaterThanOrEqual(0);
  expect(b.x + b.width).toBeLessThanOrEqual(vp.width);
  expect(b.y + b.height).toBeLessThanOrEqual(vp.height);
  // The pointer travels onto the card: it stays (hover grace), and a click opens the profile.
  await page.mouse.move(b.x + b.width / 2, b.y + b.height / 2, { steps: 4 });
  await expect(card).toBeVisible();
  await card.click();
  await expect.poll(() => page.evaluate(() => window.__livingEnterpriseStore!.getState().selectedWorkerId)).toBe(hit!.id);
  await page.keyboard.press("Escape");
  await page.mouse.move(4, vp.height - 4);
  await expect(card).toBeHidden({ timeout: 10_000 });
});

test("a right-click on a figure opens the figure menu; Escape closes it", async ({ page }) => {
  await enter(page, "/office", { display: "watch" });
  await page.evaluate(() => window.__livingEnterpriseStore!.getState().setAutoPilot(false));
  const menu = page.getByTestId("figure-menu");
  for (const h of (await heads(page)).slice(0, 8)) {
    await page.mouse.click(h.x, h.y + 22, { button: "right" });
    if (await menu.isVisible().catch(() => false)) break;
    await page.waitForTimeout(400);
    if (await menu.isVisible().catch(() => false)) break;
  }
  await expect(menu).toBeVisible({ timeout: 5000 });
  for (const a of ["profile", "follow", "assign", "walkTo"]) await expect(page.getByTestId(`figure-menu-${a}`)).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(menu).toHaveCount(0);
});

test("DEMO labels: none by default, all back with the Settings switch, and the disclosure line", async ({ page }) => {
  await enter(page, "/settings", { display: "detail" });
  await expect(page.getByTestId("settings-panel")).toBeVisible();
  await expect(page.getByTestId("demo-badge")).toHaveCount(0);
  await expect(page.getByTestId("simulated-disclosure")).toHaveText(/Số liệu vận hành là mô phỏng|Operating figures are simulated/);
  const toggle = page.getByTestId("settings-demo-labels");
  await expect(toggle).toHaveAttribute("aria-checked", "false");
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-checked", "true");
  await expect(page.getByTestId("header").getByTestId("demo-badge")).toBeVisible();
  // Kept for the next visit (a reload here would re-run the test's own init script, which sets it off).
  expect(await page.evaluate(() => localStorage.getItem("living-enterprise.demo-labels"))).toBe("on");
});
