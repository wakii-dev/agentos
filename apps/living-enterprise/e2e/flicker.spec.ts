/**
 * Calm and sharp on a high-DPI screen (crisp slice, owner 2026-11-08 on an Apple M2 Retina: "hình bị bể, đèn chớp
 * chớp nhức mắt, không mượt và nét"). At 1440×900 CSS with deviceScaleFactor 2 and the camera held still, every
 * frame drawn to the screen is sampled and each 4 px cell's luminance followed over time (e2e/helpers/flicker.ts):
 *
 *   - no region flashes more than 3 times a second (WCAG 2.3.1 general flash, and a softer L* rule for blinks too
 *     dim to be a WCAG flash on a dark office), in the default, floor-1 and tower-section views and with a failed
 *     desk on screen. Measured on the light: the people are taken out of the picture for the gated recording (a
 *     figure walking past a cell is motion, not a flash); the recording with them is reported beside it;
 *   - nothing jumps: no large share of the picture changes abruptly in one frame;
 *   - the quality tier does not pop: on "auto" the render size and tier change at most once over the run;
 *   - the scene is drawn from the screen's real pixel ratio, with edge smoothing.
 *
 * Every number lands in the gitignored tmp/r3/flicker/ (one JSON per test) for the handoff.
 */
import { expect, test, type Page } from "@playwright/test";
import { mkdir, writeFile } from "node:fs/promises";
import { enter } from "./helpers/shell";
import { describeBlobs, holdStill, recordFlicker, renderState, showPeople, type FlickerReport } from "./helpers/flicker";

test.use({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });

const OUT = "../../tmp/r3/flicker";
async function save(name: string, data: unknown): Promise<void> {
  await mkdir(OUT, { recursive: true });
  await writeFile(`${OUT}/${name}.json`, JSON.stringify(data, null, 2));
}
async function crop(page: Page, name: string): Promise<void> {
  await mkdir(OUT, { recursive: true });
  // 720×450 CSS at scale 2 = 1440×900 device pixels: the real pixels, small enough to read.
  await page.screenshot({ path: `${OUT}/${name}.png`, clip: { x: 360, y: 225, width: 720, height: 450 } });
}

/** Most flashes per second allowed anywhere (WCAG 2.3.1). */
const MAX_FLASHES = 3;
/** Share of the screen allowed to jump by JUMP_L in one frame (people walking, nothing more). */
const MAX_JUMP_SHARE = 0.02;

async function setQuality(page: Page, q: string): Promise<void> {
  await page.evaluate((v) => window.__livingEnterpriseStore!.getState().setQuality(v as "auto"), q);
}

/** The first seconds compile shaders and upload the building: wait for a steady frame count. */
async function warm(page: Page): Promise<void> {
  await expect.poll(async () => {
    const a = await page.evaluate(() => window.__le_scene?.render?.frame ?? 0);
    await page.waitForTimeout(1000);
    return (await page.evaluate(() => window.__le_scene?.render?.frame ?? 0)) - a;
  }, { timeout: 90_000, intervals: [0] }).toBeGreaterThanOrEqual(10);
}

const line = (r: FlickerReport) => `${r.fps} fps sampled, wcag ${r.maxFlashesPerS}/s (${r.flashingCells} cells > 3), soft ${r.maxSoftPerS}/s, steady ${r.maxRatePerS}/s (${r.softCells} cells > 3), jump ${(r.maxJumpShare * 100).toFixed(2)} %, shift ${(r.maxShiftShare * 100).toFixed(2)} %`;

async function expectCalm(page: Page, r: FlickerReport, what: string): Promise<void> {
  // People are out of the picture while the parts are looked up, as they were for the recording.
  await showPeople(page, false);
  const where = await describeBlobs(page, r);
  await showPeople(page, true);
  expect(r.frames, `${what}: too few frames sampled`).toBeGreaterThan(30);
  expect(r.maxFlashesPerS, `${what}: a region flashes (WCAG) — ${where}`).toBeLessThanOrEqual(MAX_FLASHES);
  expect(r.maxSoftPerS, `${what}: a region blinks — ${where}`).toBeLessThanOrEqual(MAX_FLASHES);
  expect(r.maxRatePerS, `${what}: a region keeps blinking — ${where}`).toBeLessThanOrEqual(MAX_FLASHES);
  expect(r.maxJumpShare, `${what}: ${(r.maxJumpShare * 100).toFixed(1)} % of the picture jumped at ${r.maxJumpAtMs} ms`).toBeLessThanOrEqual(MAX_JUMP_SHARE);
}

/** The gated recording (light only) and the reported one (people in). */
async function record(page: Page): Promise<{ light: FlickerReport; all: FlickerReport }> {
  const all = await recordFlicker(page, 5000);
  await showPeople(page, false);
  const light = await recordFlicker(page, 6000);
  await showPeople(page, true);
  return { light, all };
}

for (const quality of ["auto", "smooth"] as const) {
  for (const view of ["executive-overview", "floor-1", "tower-section"] as const) {
    test(`${quality} · ${view}: no region flashes and nothing jumps with the camera still`, async ({ page }) => {
      test.setTimeout(180_000);
      await enter(page, "/office", { display: "watch" });
      await setQuality(page, quality);
      await warm(page);
      await holdStill(page, view);
      // Let the auto tier make its one decision before the camera is held (the next test is about that decision).
      await page.waitForTimeout(quality === "auto" ? 8000 : 2000);
      await holdStill(page, view);
      const before = await renderState(page);
      const { light, all } = await record(page);
      const after = await renderState(page);
      await crop(page, `${quality}-${view}`);
      await save(`${quality}-${view}`, { render: { before, after }, light, all });
      console.log(`[flicker] ${quality} ${view}: light ${line(light)} | with people ${line(all)} | render ${after.bufferW}×${after.bufferH} = ${after.share} of device px, ${after.tier}/${after.fx}`);
      await expectCalm(page, light, `${quality} ${view}`);
      expect(after, "the render changed while the camera was held").toEqual(before);
    });
  }
}

/** A mission that leaves a desk FAILED, paused just after the failure, and the floor that desk is on. */
async function failedDesk(page: Page): Promise<{ missionId: string; workerId: string; floor: number } | null> {
  return page.evaluate(() => {
    const store = window.__livingEnterpriseStore!;
    const s = store.getState();
    for (const m of s.missions) {
      s.selectMission(m.id);
      for (let t = 0; t <= m.durationMs; t += 500) {
        store.getState().seek(t);
        const st = store.getState();
        const w = st.workers.find((x) => st.snapshot.workerStates[x.id] === "FAILED");
        if (w) { store.getState().pause(); return { missionId: m.id, workerId: w.id, floor: Math.round((w.workstation.position[1] ?? 0) / 4.6) }; }
      }
    }
    return null;
  });
}

test("a failed desk on screen: its screen does not flash", async ({ page }) => {
  test.setTimeout(180_000);
  await enter(page, "/office", { display: "watch" });
  await warm(page);
  const failed = await failedDesk(page);
  expect(failed, "no scripted mission leaves a desk FAILED").not.toBeNull();
  await page.evaluate((id) => window.__livingEnterpriseStore!.getState().focusWorker(id), failed!.workerId);
  await page.waitForTimeout(4000);
  await holdStill(page, null);
  // The camera is on the failed desk: its screen is in the frame.
  expect(await page.evaluate(() => window.__livingEnterpriseStore!.getState().camera.workerId)).toBe(failed!.workerId);
  const { light, all } = await record(page);
  const state = await page.evaluate((id) => { const s = window.__livingEnterpriseStore!.getState(); return s.snapshot.workerStates[id]; }, failed!.workerId);
  await crop(page, "failed-desk");
  await save("failed-desk", { failed, state, light, all });
  console.log(`[flicker] failed desk ${failed!.workerId} (${state}): light ${line(light)} | with people ${line(all)}`);
  expect(state).toBe("FAILED");
  await expectCalm(page, light, "failed desk");
});

test("auto: the render size and tier change at most once while the views change", async ({ page }) => {
  test.setTimeout(180_000);
  await enter(page, "/office", { display: "watch" });
  await setQuality(page, "auto");
  const log: { atMs: number; bufferW: number; tier: string | null; fx: string | null }[] = [];
  const t0 = Date.now();
  const views = ["executive-overview", "tower-section", "floor-1", "floor-2", "executive-overview", "tower-section"];
  for (const v of views) {
    await page.evaluate((p) => { const s = window.__livingEnterpriseStore!.getState(); s.setAutoPilot(false); s.setCameraPreset(p as "floor-1"); }, v);
    for (let i = 0; i < 12; i++) {
      const st = await renderState(page);
      const last = log[log.length - 1];
      if (!last || last.bufferW !== st.bufferW || last.tier !== st.tier || last.fx !== st.fx) log.push({ atMs: Date.now() - t0, bufferW: st.bufferW, tier: st.tier, fx: st.fx });
      await page.waitForTimeout(500);
    }
  }
  await save("auto-changes", log);
  console.log(`[flicker] auto changes over ${Math.round((Date.now() - t0) / 1000)} s: ${JSON.stringify(log)}`);
  expect(log.length - 1, `the render changed ${log.length - 1} times: ${JSON.stringify(log)}`).toBeLessThanOrEqual(1);
});

/**
 * Largest one-frame change of the whole picture's mean lightness while "auto" settles, L*. Still frames measured
 * 0.35–0.84 (people in or out); the before build's auto runs, whose tier popped (AO, bloom and reflections switching),
 * 1.43–2.39 (crisp handoff). A change of resolution alone also redraws fine edges (`shift`, logged): detail, not a flash.
 */
const MAX_SETTLE_MEAN_STEP_L = 1;

test("auto: its one change of resolution shows no flash or pop", async ({ page }) => {
  test.setTimeout(180_000);
  await enter(page, "/office", { display: "watch" });
  await setQuality(page, "high");
  await warm(page);
  await holdStill(page, "executive-overview");
  await page.waitForTimeout(2000);
  await holdStill(page, "executive-overview");
  await showPeople(page, false);
  const before = await renderState(page);
  // A new choice measures again (Office3D runKey): the settle falls inside the recording.
  await setQuality(page, "auto");
  const r = await recordFlicker(page, 8000);
  const after = await renderState(page);
  const settled = await page.evaluate(() => window.__le_settled ?? null);
  await showPeople(page, true);
  await save("auto-settle", { before, after, settled, light: r });
  console.log(`[flicker] auto settle: ${before.share} → ${after.share} of device px (${after.tier}/${after.fx}), settled ${JSON.stringify(settled)}: ${line(r)}, mean step ${r.maxMeanStepL} L*`);
  expect(settled?.key, "auto did not settle within the recording").toBe(`auto@${before.devicePixelRatio}`);
  expect(r.maxJumpShare, `${(r.maxJumpShare * 100).toFixed(2)} % of the picture jumped at ${r.maxJumpAtMs} ms`).toBeLessThanOrEqual(MAX_JUMP_SHARE);
  expect(r.maxMeanStepL, `the whole picture's lightness stepped by ${r.maxMeanStepL} L* in one frame`).toBeLessThanOrEqual(MAX_SETTLE_MEAN_STEP_L);
});

test("high-DPI: the scene starts from the screen's real pixel ratio, settles at most once, with edge smoothing", async ({ page }) => {
  test.setTimeout(120_000);
  await enter(page, "/office", { display: "watch" });
  const rows: Record<string, Awaited<ReturnType<typeof renderState>>> = {};
  // "high" starts on every device pixel (capped at 2); since final-fix it settles its resolution once, like "auto", and
  // never its look (the M2 Retina ran it at 35–40 fps at the screen's 2×).
  await setQuality(page, "high");
  await warm(page);
  await page.waitForTimeout(1500);
  const highStart = await renderState(page);
  for (const q of ["high", "auto", "smooth"]) {
    if (q !== "high") await setQuality(page, q);
    await warm(page);
    await page.waitForTimeout(9000);
    rows[q] = await renderState(page);
  }
  await save("render-size", { highStart, ...rows });
  console.log(`[flicker] render size at dpr 2: high at start ${JSON.stringify(highStart)}, then ${JSON.stringify(rows)}`);
  expect(highStart.share).toBeGreaterThanOrEqual(0.99);
  // Settled, "high" keeps its full look and at least one pixel per CSS pixel.
  expect(rows.high).toMatchObject({ tier: "full", fx: "full" });
  expect(rows.high.bufferW).toBeGreaterThanOrEqual(rows.high.cssW);
  // Every tier smooths its edges (SMAA, FXAA or multisampling) — read from the post-FX tier in use.
  for (const q of Object.keys(rows)) expect(rows[q].fx, `${q}: no post-FX tier`).not.toBeNull();
});
