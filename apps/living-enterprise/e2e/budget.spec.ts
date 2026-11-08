/**
 * Render budget (spec R-30, T-10). Draw calls per scenario, read from the scene's own per-frame counters
 * (`window.__le_scene.render`: every pass of the frame, shadow map, scene and post-FX), written to
 * test-results/budget.json. Targets: the default frame and every other scenario 250, Two futures (the
 * split view) 300, the tower in section 450 (Gate 6B). A scenario over its target is green only with
 * a row for it in e2e/budget-exceptions.json (measured calls and FPS, machine, blind verdict "đẹp hơn",
 * date) and no more draw calls than that row records.
 *
 * FPS: Smooth ("Mượt", owner 2026-11-08) holds >= 45 fps on the GPU lane; skipped on SwiftShader, where a
 * frame rate means nothing. The hard FPS gate for every scenario and quality is scripts/fps-probe.cjs.
 */
import { expect, test, type Page } from "@playwright/test";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { glLane } from "./helpers/glLane";

const TARGET = 250;
const SPLIT_TARGET = 300;
const SECTION_TARGET = 450;
const MIN_FPS = 45;

interface Exception { scenario: string; calls: number; fps: number; machine: string; blindVerdict: string; date: string }
const EXCEPTIONS: Exception[] = JSON.parse(readFileSync("e2e/budget-exceptions.json", "utf8")).exceptions;

interface Scenario { name: string; target: number; enter: (page: Page) => Promise<boolean>; leave: (page: Page) => Promise<void> }

const store = <T,>(page: Page, fn: string) => page.evaluate(`(() => { const s = window.__livingEnterpriseStore.getState(); return (${fn})(s); })()`) as Promise<T>;
const has = (page: Page, action: string) => store<boolean>(page, `(s) => typeof s.${action} === "function"`);
const toOverview = async (page: Page) => { await store(page, `(s) => { s.setCameraPreset("executive-overview"); }`); };

const LENSES = ["wip", "backlog", "overload", "cost", "bottleneck"] as const;

const SCENARIOS: Scenario[] = [
  { name: "default", target: TARGET, enter: async () => true, leave: async () => {} },
  ...LENSES.map((lens): Scenario => ({
    name: `xray-${lens}`,
    target: TARGET,
    enter: async (page) => { if (!(await has(page, "setXray"))) return false; await store(page, `(s) => s.setXray(true, "${lens}")`); return true; },
    leave: async (page) => { await store(page, `(s) => s.setXray(false)`); },
  })),
  {
    name: "two-futures",
    target: SPLIT_TARGET,
    enter: async (page) => {
      if (!(await has(page, "openWhatIf")) || !(await has(page, "setSplit"))) return false;
      await store(page, `(s) => { s.openWhatIf({ groupId: "finance", workers: 2, capacity: 1, budgetUsd: 0 }); window.__livingEnterpriseStore.getState().setSplit(true); }`);
      return store<boolean>(page, `(s) => s.split === true`);
    },
    leave: async (page) => { await store(page, `(s) => s.closeWhatIf()`); },
  },
  {
    name: "day",
    target: TARGET,
    enter: async (page) => { if (!(await has(page, "startDay"))) return false; await store(page, `(s) => s.startDay(Date.now())`); return true; },
    leave: async (page) => { await store(page, `(s) => s.stopDay()`); },
  },
  ...([0, 2] as const).map((f): Scenario => ({
    name: `walk-floor${f}`,
    target: TARGET,
    enter: async (page) => { await page.evaluate((floor) => window.__le_walkStore!.getState().enter(floor), f); return true; },
    leave: async (page) => { await page.evaluate(() => window.__le_walkStore!.getState().exit()); },
  })),
  {
    name: "tower-section",
    target: SECTION_TARGET,
    enter: async (page) => { await store(page, `(s) => s.setCameraPreset("tower-section")`); return true; },
    leave: toOverview,
  },
];

async function enter(page: Page): Promise<void> {
  await page.goto("/office");
  await page.waitForFunction(() => !!window.__livingEnterpriseStore && !!document.querySelector('[data-testid="stage"]'), null, { timeout: 60_000 });
  await page.evaluate(() => { const s = window.__livingEnterpriseStore!.getState(); s.setAutoPilot(false); s.setIntro("done"); });
  await page.waitForFunction(() => !!window.__le_scene?.render, null, { timeout: 60_000 });
}

/** Draw calls over `frames` rendered frames: the median (what the scenario costs) and the most in one frame. */
async function drawCalls(page: Page, frames = 40): Promise<{ median: number; max: number }> {
  const calls = await page.evaluate((n) => new Promise<number[]>((done) => {
    const out: number[] = [];
    let last = -1;
    const tick = () => {
      const r = window.__le_scene!.render;
      if (r && r.frame !== last) { last = r.frame; out.push(r.calls); }
      if (out.length >= n) done(out); else requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }), frames);
  const sorted = [...calls].sort((a, b) => a - b);
  return { median: sorted[Math.floor(sorted.length / 2)], max: sorted[sorted.length - 1] };
}

async function fps(page: Page, ms: number): Promise<number> {
  return page.evaluate((ms) => new Promise<number>((done) => {
    let n = 0;
    const t0 = performance.now();
    const tick = (now: number) => { n++; if (now - t0 < ms) requestAnimationFrame(tick); else done((n * 1000) / (now - t0)); };
    requestAnimationFrame(tick);
  }), ms);
}

test.describe("render budget (R-30)", () => {
  test("every scenario draws within its target, or within its recorded exception", async ({ page }) => {
    test.setTimeout(300_000);
    await enter(page);
    await page.waitForTimeout(3000);
    const rows: { scenario: string; target: number; median: number | null; max: number | null; skipped?: string; exception?: Exception }[] = [];
    const bad: string[] = [];
    for (const sc of SCENARIOS) {
      if (!(await sc.enter(page))) { rows.push({ scenario: sc.name, target: sc.target, median: null, max: null, skipped: "feature not built yet (store action missing)" }); continue; }
      await page.waitForTimeout(3000);
      const c = await drawCalls(page);
      const ex = EXCEPTIONS.find((e) => e.scenario === sc.name);
      rows.push({ scenario: sc.name, target: sc.target, ...c, exception: ex });
      if (c.median > sc.target) {
        if (!ex) bad.push(`${sc.name}: ${c.median} draw calls > target ${sc.target}, no row in e2e/budget-exceptions.json`);
        else if (ex.blindVerdict !== "đẹp hơn" || ex.fps < MIN_FPS) bad.push(`${sc.name}: exception row lacks the blind verdict "đẹp hơn" or FPS >= ${MIN_FPS}`);
        else if (c.median > ex.calls) bad.push(`${sc.name}: ${c.median} draw calls > the ${ex.calls} its exception records`);
      }
      await sc.leave(page);
      await page.waitForTimeout(1500);
    }
    mkdirSync("test-results", { recursive: true });
    writeFileSync("test-results/budget.json", JSON.stringify({ at: new Date().toISOString(), lane: glLane(), rows }, null, 2));
    expect(rows.find((r) => r.scenario === "default")?.median, "the default frame was measured").not.toBeNull();
    expect(bad).toEqual([]);
  });

  test("Smooth (Mượt) holds 45 fps on the default view, persists, and draws its fixed profile", async ({ page }) => {
    test.setTimeout(180_000);
    await enter(page);
    // Chosen from the header's one-click switch, like a visitor would.
    await page.getByTestId("display-button").click();
    await page.getByTestId("display-smooth").click();
    await expect(page.getByTestId("display-smooth")).toHaveAttribute("aria-checked", "true");
    await page.keyboard.press("Escape");
    await expect(page.getByTestId("office-canvas")).toHaveAttribute("data-render-tier", "smooth");
    await expect.poll(() => page.evaluate(() => window.__livingEnterpriseFx?.tier ?? null)).toBe("smooth");
    // Kept for the next visit.
    await page.reload();
    await page.waitForFunction(() => !!window.__livingEnterpriseStore, null, { timeout: 60_000 });
    expect(await page.evaluate(() => window.__livingEnterpriseStore!.getState().quality)).toBe("smooth");
    await enter(page);
    test.skip(glLane() === "swiftshader", "SwiftShader is software WebGL: its frame rate says nothing about a real machine");
    await page.waitForTimeout(4000);
    const measured = await fps(page, 5000);
    console.log(`Smooth default view: ${measured.toFixed(1)} fps`);
    expect(measured).toBeGreaterThanOrEqual(MIN_FPS);
  });
});
