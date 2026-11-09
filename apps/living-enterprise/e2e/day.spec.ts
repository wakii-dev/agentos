/**
 * "Một ngày trong 60 giây" in a real browser (spec R-20, T-17), opened from the header's "Thêm" menu (owner 2026-11-08:
 * off the main screen): one click plays 08:00–18:00 in 60 s and
 * ends on the summary card, whose numbers are the counters' last; Stop or Esc halfway puts the office back
 * (mission, time, playback, camera); reduced motion never flies the camera and the counters step; Live counts
 * only what the platform gives (N/A without it). The intro under reduced motion: skipped, except in a
 * presentation, which always plays it (one rule for the camera and the overlay).
 */
import { copyFileSync, mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { collectErrors, enter, switchToLiveMode } from "./helpers/shell";

const OUT = "test-results/showcase";
/** Playwright empties test-results at the start of every run: keep a copy in the repo's tmp/ (gitignored). */
const KEEP = resolve(process.cwd(), "../../tmp/r3/showcase");

async function capture(page: Page, name: string): Promise<void> {
  mkdirSync(OUT, { recursive: true });
  mkdirSync(KEEP, { recursive: true });
  const file = `${OUT}/${name}.png`;
  await page.screenshot({ path: file });
  copyFileSync(file, `${KEEP}/${name}.png`);
}

interface Office { missionId: string; tMs: number; playback: string; autoPilot: boolean; preset: string; department: string | null; workerId: string | null; focused: string | null }
const office = (page: Page): Promise<Office> => page.evaluate(() => {
  const s = window.__livingEnterpriseStore!.getState();
  return { missionId: s.missionId, tMs: s.tMs, playback: s.playback, autoPilot: s.autoPilot, preset: s.camera.preset, department: s.camera.department ?? null, workerId: s.camera.workerId ?? null, focused: s.focusedDepartment };
});

/** Opens a secondary feature from the header's "Thêm" menu (owner 2026-11-08: off the main screen); the menu closes. */
async function openFromMore(page: Page, id: string): Promise<void> {
  const menu = page.getByTestId("more-menu");
  if (!(await menu.isVisible())) await page.getByTestId("more-button").click();
  const item = page.getByTestId(`more-item-${id}`);
  await expect(item).not.toHaveAttribute("aria-disabled", "true");
  await item.click();
  await expect(menu).toHaveCount(0);
}

const COUNTERS = ["tasks", "hours", "usd"] as const;
const digits = (s: string) => Number(s.replace(/[^\d]/g, ""));
const counterTexts = (page: Page) => Promise.all(COUNTERS.map((k) => page.getByTestId(`day-counter-${k}-value`).innerText()));

test.describe.configure({ mode: "serial" });

test("one click plays the day in 60 s; the counters only grow; the summary shows their last numbers", async ({ page }) => {
  test.setTimeout(180_000);
  const errors = collectErrors(page);
  await enter(page, "/office", { display: "watch" });
  // The proposal card on, so that it can be seen to step aside.
  await openFromMore(page, "watch");
  await expect(page.getByTestId("watch-card")).toBeVisible({ timeout: 15_000 });
  await openFromMore(page, "day");
  const overlay = page.getByTestId("day-overlay");
  await expect(overlay).toBeVisible();
  await expect(page.getByTestId("day-intro")).toBeVisible();
  await capture(page, "day-1-intro");
  await expect(page.getByTestId("watch-card"), "the proposal card steps aside while the day plays").toHaveCount(0);

  await expect(overlay).toHaveAttribute("data-kind", "moment", { timeout: 20_000 });
  await expect(page.getByTestId("day-caption")).not.toHaveText("");
  await capture(page, "day-2-moment");

  // Sample the counters until the summary: never down.
  let prev = [0, 0, 0];
  const summary = page.getByTestId("day-summary");
  while (!(await summary.isVisible())) {
    const now = (await counterTexts(page)).map(digits);
    now.forEach((v, i) => expect(v, `${COUNTERS[i]} went down`).toBeGreaterThanOrEqual(prev[i]));
    prev = now;
    const elapsed = await page.evaluate(() => Date.now() - window.__livingEnterpriseStore!.getState().day.startedAt!);
    expect(elapsed, "no summary after 62 s").toBeLessThan(62_000);
    await page.waitForTimeout(1_000);
  }
  const at = await page.evaluate(() => Date.now() - window.__livingEnterpriseStore!.getState().day.startedAt!);
  expect(at, "the summary came before 58 s").toBeGreaterThanOrEqual(58_000);
  expect(at).toBeLessThanOrEqual(62_000);
  await expect(page.getByTestId("day-clock")).toHaveText("18:00");
  const last = await counterTexts(page);
  for (const [i, k] of COUNTERS.entries()) await expect(page.getByTestId(`day-summary-${k}`)).toHaveText(last[i]);
  expect(digits(last[0])).toBeGreaterThan(0);
  await expect(page.getByTestId("day-summary-moment")).toHaveCount(3);
  await expect(page.getByTestId("day-replay")).toBeVisible();
  await capture(page, "day-3-summary");

  await page.getByTestId("day-close").click();
  await expect(overlay).toHaveCount(0);
  expect(await page.evaluate(() => window.__livingEnterpriseStore!.getState().day.playing)).toBe(false);
  expect(errors.filter((e) => !/WebGL|GPU|swiftshader/i.test(e))).toEqual([]);
});

test("stopping halfway, by Esc or the Stop button, puts the office back as it was", async ({ page }) => {
  test.setTimeout(120_000);
  await enter(page, "/office", { display: "watch" });
  await page.evaluate(() => {
    const store = window.__livingEnterpriseStore!;
    store.getState().selectMission("m_hr");
    store.getState().seek(200_000);
    store.getState().focusDepartment("legal");
  });
  const before = await office(page);
  expect(before).toMatchObject({ missionId: "m_hr", tMs: 200_000, playback: "paused", focused: "legal" });

  for (const how of ["escape", "button"] as const) {
    await openFromMore(page, "day");
    const overlay = page.getByTestId("day-overlay");
    await expect(overlay).toHaveAttribute("data-kind", "moment", { timeout: 20_000 });
    // The replay really drives the office: another mission, the camera on the moment.
    const during = await office(page);
    expect(during.missionId).not.toBe("m_hr");
    if (how === "escape") await page.keyboard.press("Escape");
    else await page.getByTestId("day-stop").click();
    await expect(overlay).toHaveCount(0);
    expect(await office(page), how).toEqual(before);
  }
});

test("reduced motion: the camera does not fly, and the counters step once per part of the day", async ({ page }) => {
  test.setTimeout(120_000);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await enter(page, "/office", { display: "watch" });
  await openFromMore(page, "day");
  const overlay = page.getByTestId("day-overlay");
  await expect(overlay).toHaveAttribute("data-reduced", "true");
  // The one cut to the overview happens as the replay mounts; nothing may move the camera after it.
  await page.waitForTimeout(500);
  const seq0 = await page.evaluate(() => window.__livingEnterpriseStore!.getState().camera.seq);
  const bySegment = new Map<string, Set<string>>();
  const kinds = new Set<string>();
  for (let i = 0; i < 60; i++) {
    const [segment, kind] = await Promise.all([overlay.getAttribute("data-segment"), overlay.getAttribute("data-kind")]);
    const text = (await counterTexts(page)).join("|");
    const [segment2] = [await overlay.getAttribute("data-segment")];
    if (segment !== null && segment === segment2) {
      kinds.add(kind ?? "");
      bySegment.set(segment, (bySegment.get(segment) ?? new Set()).add(text));
    }
    await page.waitForTimeout(200);
  }
  expect([...kinds], "the sample should cover a moment and a fast part").toEqual(expect.arrayContaining(["moment", "fast"]));
  for (const [segment, texts] of bySegment) expect([...texts], `segment ${segment}`).toHaveLength(1);
  expect(await page.evaluate(() => window.__livingEnterpriseStore!.getState().camera.seq), "a camera move under reduced motion").toBe(seq0);
  await page.keyboard.press("Escape");
  await expect(overlay).toHaveCount(0);
});

test("reduced motion skips the intro, but a presentation always plays it, camera and overlay alike", async ({ page }) => {
  test.setTimeout(120_000);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await enter(page, "/office");
  const overlay = page.getByTestId("intro-overlay");
  const intro = () => page.evaluate(() => window.__livingEnterpriseStore!.getState().intro);

  // Outside a presentation a replay goes straight to the office: no camera path, no letterbox.
  await page.evaluate(() => window.__livingEnterpriseStore!.getState().setIntro("pending"));
  await expect.poll(intro, { timeout: 10_000 }).toBe("done");
  await expect(overlay).toHaveAttribute("data-reduced", "true");
  await expect(page.getByTestId("intro-caption")).toHaveCount(0);
  await expect(page.getByTestId("intro-title-card")).toBeHidden({ timeout: 10_000 });

  // The presentation opens on the intro and plays it whole: the camera path runs (the scene keeps it
  // "playing" past the first frames) and the overlay shows its captions.
  await page.getByRole("button", { name: /Trình chiếu|Present/ }).first().click();
  await expect(page.getByTestId("presentation-mode")).toBeVisible();
  await expect.poll(intro, { timeout: 15_000 }).toBe("playing");
  await expect(overlay).toHaveAttribute("data-reduced", "false");
  await expect(page.getByTestId("intro-caption")).toBeVisible({ timeout: 10_000 });
  await page.waitForTimeout(3_000);
  expect(await intro(), "the intro stopped under reduced motion during the presentation").toBe("playing");
  await capture(page, "day-5-presentation-intro");

  // Leaving the show mid-intro gives the viewer's preference back: the intro ends there.
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("presentation-mode")).toBeHidden();
  await expect.poll(intro, { timeout: 10_000 }).toBe("done");
  await expect(overlay).toHaveAttribute("data-reduced", "true");
});

test("Live without the platform: every counter is N/A, never a scripted number", async ({ page }) => {
  test.setTimeout(90_000);
  await enter(page, "/office", { display: "watch" });
  await switchToLiveMode(page);
  await openFromMore(page, "day");
  await expect(page.getByTestId("day-overlay")).toBeVisible();
  await expect(page.getByTestId("day-intro")).toContainText(/Hôm nay|Today/);
  for (const k of COUNTERS) await expect(page.getByTestId(`day-counter-${k}-value`)).toHaveText("N/A");
  await capture(page, "day-4-live");
  await page.waitForTimeout(3_000);
  for (const k of COUNTERS) await expect(page.getByTestId(`day-counter-${k}-value`)).toHaveText("N/A");
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("day-overlay")).toHaveCount(0);
  expect(await page.evaluate(() => window.__livingEnterpriseStore!.getState().mode)).toBe("live");
});
