/**
 * Shared helpers for the shell smoke specs (smoke*.spec.ts) and command.spec.ts: entering the office
 * past the intro, real-geometry measurements, and the reveal's continue button.
 */
import { expect, type Locator, type Page } from "@playwright/test";

export const VIEWPORTS = [{ width: 1440, height: 900 }, { width: 1280, height: 720 }] as const;

export interface Box { x: number; y: number; width: number; height: number }

export function collectErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error") errors.push(`console: ${m.text()}`); });
  return errors;
}

export type DisplayPresetId = "watch" | "lead" | "detail";
export interface EnterOptions {
  /**
   * What is on screen (src/engine/display.ts). The app opens calm ("watch": no KPI strip, team strip or
   * timeline); the shell specs were written against every layer, so they ask for "detail" unless a
   * test is about the calm default itself.
   */
  display?: DisplayPresetId;
  /** Settings → "Hiện nhãn DEMO" (off by default, R6-6), for the tests about where the badges sit. */
  demoLabels?: boolean;
}

/**
 * Past the intro and the title card: the chrome is up and nothing covers it. The display choice and
 * the DEMO-label switch are written to localStorage before the app loads, so the first frame is
 * already the one the test asked for. Through the store, not
 * the Skip button: SwiftShader can block the main thread for the intro's whole 18 s, so a real click
 * may land after the button is gone. Skipping itself is exercised in the first test.
 */
export async function presetDisplay(page: Page, opts: EnterOptions = {}): Promise<void> {
  const { display = "detail", demoLabels = false } = opts;
  await page.addInitScript(({ display, demoLabels }) => {
    localStorage.setItem("living-enterprise.display", JSON.stringify({ preset: display }));
    localStorage.setItem("living-enterprise.demo-labels", demoLabels ? "on" : "off");
  }, { display, demoLabels });
}

export async function enter(page: Page, path: string, opts: EnterOptions = {}): Promise<void> {
  await presetDisplay(page, opts);
  await page.goto(path);
  await page.waitForFunction(() => !!window.__livingEnterpriseStore && !!document.querySelector('[data-testid="stage"]'), null, { timeout: 60_000 });
  // A scene mounting late can still flip "pending" to "playing": insist until "done" holds.
  await expect.poll(() => page.evaluate(() => {
    const s = window.__livingEnterpriseStore!.getState();
    if (s.intro !== "done") s.setIntro("done");
    return window.__livingEnterpriseStore!.getState().intro;
  }), { timeout: 30_000 }).toBe("done");
  await expect(page.getByTestId("intro-title-card")).toBeHidden({ timeout: 60_000 });
}

/** A value as it may render in either locale: 2400 → /\$2[.,]400/. */
export function money(value: number): RegExp {
  return new RegExp(`\\$${value.toLocaleString("en-US").replace(/,/g, "[.,]")}`);
}

export async function box(locator: Locator): Promise<Box> {
  const b = await locator.boundingBox();
  if (!b) throw new Error(`no bounding box for ${locator.toString()}`);
  return b;
}

export const overlaps = (a: Box, b: Box) => a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;

/** Content wider or taller than its box is clipped content — the "$77" for "$77,000" bug. */
export async function expectNotClipped(locator: Locator): Promise<void> {
  const fit = await locator.evaluate((el) => ({ sw: el.scrollWidth, cw: el.clientWidth, text: el.textContent }));
  expect(fit.sw, `"${fit.text}" is cut: ${fit.sw}px of content in ${fit.cw}px`).toBeLessThanOrEqual(fit.cw);
}

export async function expectKpisFit(page: Page, viewport: { width: number }): Promise<void> {
  const bar = page.getByTestId("kpi-bar");
  await expect(bar.getByRole("link")).toHaveCount(5);
  for (const id of ["value", "hours", "cost", "success", "active"]) {
    await expectNotClipped(page.getByTestId(`kpi-${id}-value`));
    await expectNotClipped(page.getByTestId(`kpi-${id}-label`));
    const tile = await box(page.getByTestId(`kpi-${id}`));
    expect(tile.x).toBeGreaterThanOrEqual(0);
    expect(tile.x + tile.width).toBeLessThanOrEqual(viewport.width);
  }
}

/** The reveal holds the stage until the executive continues; the button arms once the staging is done. */
export async function dismissReveal(page: Page): Promise<void> {
  const cont = page.getByTestId("reveal-continue");
  await expect(cont).toBeEnabled({ timeout: 30_000 });
  await cont.click();
  await expect(page.getByTestId("value-reveal")).toBeHidden({ timeout: 15_000 });
}

/** The mission whose script ends with a failed step, or null if the cast has none. */
export async function stoppedMissionId(page: Page): Promise<string | null> {
  return page.evaluate(() => {
    const store = window.__livingEnterpriseStore!;
    const s = store.getState();
    for (const m of s.missions) {
      s.selectMission(m.id);
      store.getState().seek(m.durationMs);
      if (store.getState().snapshot.failedSteps > 0) { store.getState().reset(); return m.id; }
    }
    store.getState().reset();
    return null;
  });
}

/** Switch the real page to Live Mode (no BFF in the smoke lane: disconnected, nothing measured yet). */
export async function switchToLiveMode(page: Page): Promise<void> {
  const crashes: string[] = [];
  page.on("pageerror", (e) => crashes.push(e.message));
  await page.evaluate(() => window.__livingEnterpriseStore!.getState().setMode("live"));
  await expect.poll(() => page.evaluate(() => window.__livingEnterpriseStore!.getState().mode)).toBe("live");
  // Switching must not unmount the app (the Stage 5 crash in the scene's pods).
  await expect(page.getByTestId("app-shell")).toBeVisible();
  expect(crashes, crashes.join("\n")).toEqual([]);
}

/**
 * Live Mode never shows simulated data: no people, no pods, no work packets (the store's links, which
 * the scene draws), no handoff bubbles, and every KPI reads N/A without a platform summary.
 */
export async function expectNothingSimulated(page: Page): Promise<void> {
  const state = await page.evaluate(() => {
    const s = window.__livingEnterpriseStore!.getState();
    return { humans: s.humans.length, links: s.snapshot.links.length, ambient: (s.snapshot.ambientWorkerIds ?? []).length };
  });
  expect(state, "simulated people, packets or background work in Live Mode").toEqual({ humans: 0, links: 0, ambient: 0 });
  await expect(page.getByTestId("pod-strip")).toHaveCount(0);
  await expect(page.getByTestId("pod-legend")).toHaveCount(0);
  await expect(page.locator('[data-testid^="pod-banner-"], [data-testid^="pod-leader-"]')).toHaveCount(0);
  await expect(page.locator('[data-testid^="speech-"]')).toHaveCount(0);
  for (const id of ["value", "hours", "cost", "success", "active"]) await expect(page.getByTestId(`kpi-${id}-value`)).toHaveText("N/A");
}
