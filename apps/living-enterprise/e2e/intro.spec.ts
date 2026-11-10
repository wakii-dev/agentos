/**
 * The intro tour in a real browser (owner 2026-11-08: "intro vào phải wow từ cái nhìn đầu tiên, dạo cty các
 * góc cinematic, sẵn demo công việc flow chạy như nào luôn"). Read through the DEV hooks
 * `window.__livingEnterpriseIntro.state()` (the tour's progress, plan and frame report, CinematicIntro.tsx),
 * the store, the active camera and the floor check (`window.__le_floorCheck`):
 *  - it plays on load: the first frame is drawn within a second of the canvas, a real Demo mission advances
 *    on the store's clock through its moments (the decision taken, the result landed with its value), the
 *    longest frame gap while it moves is reported, and it comes to rest on the overview with the office
 *    still running;
 *  - Skip, early and late, and Replay, from the header and mid-tour, land cleanly on the overview with the
 *    mission consistent;
 *  - the beats are captured at 1440×900 into ../../tmp/le-fix3/camera/intro/ for the orchestrator's blind review (the
 *    decision as it lands, the value created once it shows, the landing before and after the tour ends), and
 *    every beat passes the floor check (no person or packet on the wrong floor);
 *  - no speech bubble shows in the scene while the tour plays (its captions tell the story).
 */
import { mkdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";
import type * as THREE from "three";
import { collectErrors } from "./helpers/shell";

const CAPTURES = resolve(dirname(fileURLToPath(import.meta.url)), "../../../tmp/le-fix3/camera/intro");

declare global {
  interface Window { __introCanvasAt?: number }
}

/** Notes the moment the office canvas appears, before the app's own code runs. */
function watchCanvas(): void {
  new MutationObserver((_, obs) => {
    if (document.querySelector('[data-testid="office-canvas"] canvas')) { window.__introCanvasAt = performance.now(); obs.disconnect(); }
  }).observe(document, { childList: true, subtree: true });
}

const tour = (page: Page) => page.evaluate(() => window.__livingEnterpriseIntro!.state());
const office = (page: Page) => page.evaluate(() => {
  const s = window.__livingEnterpriseStore!.getState();
  return { intro: s.intro, missionId: s.missionId, tMs: s.tMs, playback: s.playback, autoPilot: s.autoPilot, speed: s.speed, status: s.snapshot.status };
});
const cameraAt = (page: Page) => page.evaluate(() => { const p = window.__livingEnterpriseCamera!.position; return [p.x, p.y, p.z]; });
const dist = (a: number[], b: number[]) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);

async function boot(page: Page): Promise<void> {
  await page.addInitScript(watchCanvas);
  // Another worker's edit can make the dev server reload the page mid-test; say so instead of failing obscurely.
  let loads = 0;
  page.on("load", () => { if (++loads > 1) console.warn("[intro] the page reloaded mid-test (dev server update)"); });
  await page.goto("/office");
  await page.waitForFunction(() => !!window.__livingEnterpriseStore && !!window.__livingEnterpriseIntro && !!window.__livingEnterpriseCamera, null, { timeout: 90_000 });
}

/** The tour is planned and warm: from here on it moves. */
async function moving(page: Page): Promise<void> {
  await expect.poll(async () => (await tour(page)).warm, { timeout: 60_000 }).toBe(true);
}

/** Done, the camera on the overview, the viewer's speed back. */
async function landed(page: Page, speedBefore: number): Promise<void> {
  await expect.poll(async () => (await office(page)).intro, { timeout: 30_000 }).toBe("done");
  const { overview } = await tour(page);
  await expect.poll(async () => dist(await cameraAt(page), overview.pos), { timeout: 10_000 }).toBeLessThan(0.5);
  expect((await office(page)).speed).toBe(speedBefore);
}

test.describe("intro tour", () => {
  test("plays on load: a real mission runs through its moments on its clock, and it settles on the overview", async ({ page }, info) => {
    test.setTimeout(240_000);
    const errors = collectErrors(page);
    await boot(page);
    const before = await office(page);
    await moving(page);
    const first = await page.evaluate(() => ({ canvasAt: window.__introCanvasAt ?? null, state: window.__livingEnterpriseIntro!.state() }));
    const firstFrameMs = first.state.firstFrameAt! - first.canvasAt!;
    const plan = first.state;
    expect(plan.missionId).toBe(before.missionId);
    expect(plan.duration).toBeGreaterThanOrEqual(40);
    expect(plan.duration).toBeLessThanOrEqual(50);
    const story = plan.shots.filter((x) => x.at !== null);
    expect(story.map((x) => x.beat)).toEqual(expect.arrayContaining(["arrival", "approval", "result"]));

    // Watch it play (lightly: one small read every 400 ms, so the watching does not cost frames).
    const samples: { t: number; beat: string; tMs: number; playback: string; missionId: string; status: string; caption: string | null; bubbles: number; lobbyBubbles: number }[] = [];
    for (;;) {
      const x = await page.evaluate(() => {
        const s = window.__livingEnterpriseStore!.getState();
        const i = window.__livingEnterpriseIntro!.state();
        return { intro: s.intro, t: i.elapsed, beat: i.beat, tMs: s.tMs, playback: s.playback, missionId: s.missionId, status: s.snapshot.status, caption: document.querySelector('[data-testid="intro-caption"]')?.textContent ?? null,
          bubbles: document.querySelectorAll('p[data-testid^="speech-"]').length, lobbyBubbles: document.querySelectorAll('[data-testid="lobby-bubble"]').length };
      });
      if (x.intro !== "playing") break;
      samples.push(x);
      await page.waitForTimeout(400);
    }
    // The office it ends on: still the filmed mission, and the attract loop still in charge.
    const end = await office(page);
    const report = await tour(page);
    expect(end.intro).toBe("done");

    // One clock, forward only, on the filmed mission; the moments happened while the tour played.
    const running = samples.filter((x) => x.playback !== "idle");
    expect(running.length).toBeGreaterThan(10);
    for (const x of running) expect(x.missionId).toBe(plan.missionId);
    for (let i = 1; i < running.length; i++) expect(running[i].tMs).toBeGreaterThanOrEqual(running[i - 1].tMs);
    const approval = story.find((x) => x.beat === "approval")!;
    const result = story.find((x) => x.beat === "result")!;
    expect(Math.max(...running.map((x) => x.tMs))).toBeGreaterThanOrEqual(result.at!);
    expect(running.some((x) => x.tMs >= approval.at! && x.t <= approval.end + 0.5)).toBe(true);
    expect(samples.some((x) => x.status === "finished")).toBe(true);
    const beats = [...new Set(samples.map((x) => x.beat))];
    for (const b of ["entry", "glide", "arrival", "approval", "result", "pullback", "section", "overview"]) expect(beats, b).toContain(b);
    // The value lands in the caption (Demo: the mission's own estimate, through the economy).
    expect(samples.some((x) => x.caption !== null && /\$\d/.test(x.caption))).toBe(true);
    // Nobody speaks in the scene while the tour plays: its captions tell the story.
    expect(samples.filter((x) => x.bubbles > 0).map((x) => `${x.t.toFixed(1)} s (${x.beat})`)).toEqual([]);
    const lobby = samples.filter((x) => x.lobbyBubbles > 0);
    if (lobby.length) console.log(`[intro] lobby visitors' bubbles seen during the tour at ${lobby.map((x) => x.t.toFixed(1)).join(", ")} s`);

    await landed(page, before.speed);
    expect(end.autoPilot).toBe(true);
    expect(end.missionId).toBe(plan.missionId);

    const gaps = `first frame ${firstFrameMs.toFixed(0)} ms after the canvas · warm-up ${(report.warmAt! - report.firstFrameAt!).toFixed(0)} ms · `
      + `longest frame gap while moving ${report.maxGapMs.toFixed(1)} ms · ${report.slowFrames} gaps over 50 ms in ${report.frames} frames`
      + ` (${report.slow.map((x) => `${x.ms.toFixed(0)} ms at ${x.t.toFixed(2)} s`).join(", ") || "none"}) · tour ${plan.duration.toFixed(1)} s`
      + ` · clock cues ${plan.cues.map((c) => `${c.kind} at ${c.at.toFixed(2)} s`).join(", ")}`;
    info.annotations.push({ type: "frames", description: gaps });
    console.log(`[intro] ${gaps}`);
    expect(errors).toEqual([]);
  });

  test("draws its first frame, the tower, within a second of the canvas appearing", async ({ page }) => {
    test.setTimeout(120_000);
    await boot(page);
    await expect.poll(async () => (await tour(page)).firstFrameAt !== null, { timeout: 60_000 }).toBe(true);
    const first = await page.evaluate(() => ({ canvasAt: window.__introCanvasAt ?? null, state: window.__livingEnterpriseIntro!.state() }));
    expect(first.canvasAt).not.toBeNull();
    expect(first.state.firstFrameAt! - first.canvasAt!).toBeLessThan(1000);
  });

  test("Skip, early or late, lands on the overview with the mission consistent", async ({ page }) => {
    test.setTimeout(180_000);
    const errors = collectErrors(page);
    await boot(page);
    const before = await office(page);
    // Early: on the tower, before the mission has started. The attract loop then starts it in the office.
    await expect.poll(async () => (await office(page)).intro, { timeout: 30_000 }).toBe("playing");
    await page.getByTestId("skip-intro").click();
    await landed(page, before.speed);
    const early = await office(page);
    expect(early.autoPilot).toBe(true);
    expect(early.missionId).toBe(before.missionId);
    await expect.poll(async () => (await office(page)).playback, { timeout: 30_000 }).toBe("running");

    // Late: replayed from the header, skipped once the mission is under way; it keeps running from where it was.
    await expect(page.getByTestId("intro-title-card")).toBeHidden({ timeout: 30_000 });
    await page.getByTestId("replay-intro").click();
    await moving(page);
    const { shots } = await tour(page);
    const arrival = shots.find((x) => x.beat === "arrival")!;
    await expect.poll(async () => (await tour(page)).elapsed, { timeout: 90_000 }).toBeGreaterThan(arrival.end);
    const mid = await office(page);
    expect(mid.playback).toBe("running");
    await page.getByTestId("skip-intro").click();
    await landed(page, before.speed);
    const late = await office(page);
    expect(late.missionId).toBe(mid.missionId);
    expect(late.playback).toBe("running");
    expect(late.autoPilot).toBe(true);
    expect(late.tMs).toBeGreaterThanOrEqual(mid.tMs);
    await expect.poll(async () => (await office(page)).tMs, { timeout: 10_000 }).toBeGreaterThan(late.tMs);
    expect(errors).toEqual([]);
  });

  test("Replay, from the header or mid-tour, starts the tour and the mission again from the top", async ({ page }) => {
    test.setTimeout(240_000);
    const errors = collectErrors(page);
    await boot(page);
    const before = await office(page);
    await moving(page);
    await page.getByTestId("skip-intro").click();
    await landed(page, before.speed);
    await expect.poll(async () => (await office(page)).tMs, { timeout: 30_000 }).toBeGreaterThan(0);

    // From the header, with the mission under way: the office goes back to the start of the selected mission.
    await expect(page.getByTestId("intro-title-card")).toBeHidden({ timeout: 30_000 });
    const selected = (await office(page)).missionId;
    await page.getByTestId("replay-intro").click();
    await expect.poll(async () => (await office(page)).intro, { timeout: 30_000 }).toBe("playing");
    const restarted = await office(page);
    expect(restarted.missionId).toBe(selected);
    expect(restarted.tMs).toBe(0);
    expect(restarted.playback).toBe("idle");
    await moving(page);
    expect((await tour(page)).elapsed).toBeLessThan(2);
    expect(dist(await cameraAt(page), (await tour(page)).overview.pos)).toBeGreaterThan(100);

    // Mid-tour (as a presentation does): once the mission runs, the tour and the mission start over.
    await expect.poll(async () => (await office(page)).playback, { timeout: 60_000 }).toBe("running");
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setIntro("pending"));
    await expect.poll(async () => { const o = await office(page); return o.intro === "playing" && o.tMs === 0; }, { timeout: 30_000 }).toBe(true);
    await moving(page);
    expect((await tour(page)).elapsed).toBeLessThan(2);
    await page.getByTestId("skip-intro").click();
    await landed(page, before.speed);
    expect(errors).toEqual([]);
  });

  test("captures each beat for the blind review, each on the right floors", async ({ page }) => {
    test.setTimeout(240_000);
    const errors = collectErrors(page);
    await boot(page);
    // The first picture, as the viewer first sees it: the tower, held while the scene warms up.
    await expect.poll(async () => (await tour(page)).firstFrameAt !== null, { timeout: 60_000 }).toBe(true);
    mkdirSync(CAPTURES, { recursive: true });
    if (!(await tour(page)).warm) await page.screenshot({ path: `${CAPTURES}/01-tower.png` });
    await moving(page);
    const plan = await tour(page);
    const shot = (beat: string) => plan.shots.find((x) => x.beat === beat)!;
    const mid = (beat: string) => (shot(beat).start + shot(beat).end) / 2;
    const glide = shot("glide");
    const approval = shot("approval");
    const decidedAt = { t: 0 };
    const atTour = (t: number) => () => page.waitForFunction((x) => window.__livingEnterpriseIntro!.state().elapsed >= x || window.__livingEnterpriseStore!.getState().intro !== "playing", t, { timeout: 90_000, polling: 50 });
    const beats: [string, () => Promise<unknown>][] = [
      ["02-lobby", atTour(shot("entry").end + 0.4)],
      ["03-glide", atTour(glide.start + (glide.end - glide.start) * 0.6)],
      ["04-work-arrives", atTour(mid("arrival"))],
      // The decision itself: the store's clock has reached it, inside the approval shot.
      ["05-approval", () => page.waitForFunction((at) => window.__livingEnterpriseStore!.getState().tMs >= at || window.__livingEnterpriseStore!.getState().intro !== "playing", approval.at!, { timeout: 90_000, polling: 50 })],
      // 0.7 s of the tour later: the decision's green tick has faded in (intro/DecisionMark.tsx: 0.4 s), whole.
      ["05b-approved", () => page.waitForFunction((x) => window.__livingEnterpriseIntro!.state().elapsed >= x || window.__livingEnterpriseStore!.getState().intro !== "playing", decidedAt.t + 0.7, { timeout: 90_000, polling: 50 })],
      // The value created, set large in the caption bar, once its fade-in is over.
      ["06-result", async () => { await page.getByTestId("intro-caption-figure").waitFor({ timeout: 90_000 }); await page.waitForTimeout(900); }],
      ["07-section", atTour(mid("section"))],
      // The tour's last frame, held there so the capture is the tour's and not the rig's.
      ["08-overview", async () => { await atTour(shot("overview").end - 0.3)(); await page.evaluate((t) => window.__livingEnterpriseIntro!.hold(t), shot("overview").end - 0.02); await page.waitForTimeout(400); }],
      // Landed: the tour is done, the floors below have gone to their shell and the orbit rig has the camera (compare with 08 for a pop), then settled.
      ["09-landed", async () => { await page.evaluate(() => window.__livingEnterpriseIntro!.hold(null)); await expect.poll(async () => (await office(page)).intro, { timeout: 30_000, intervals: [50] }).toBe("done"); await page.waitForTimeout(250); }],
      ["10-settled", () => page.waitForTimeout(3000)],
    ];
    for (const [name, reach] of beats) {
      await reach();
      await page.screenshot({ path: `${CAPTURES}/${name}.png` });
      if (name === "05-approval") decidedAt.t = await page.evaluate(() => window.__livingEnterpriseIntro!.state().elapsed);
      const pose = await page.evaluate(() => { const c = window.__livingEnterpriseCamera as THREE.PerspectiveCamera; return { p: c.position.toArray().map((v) => +v.toFixed(2)), fov: +c.fov.toFixed(1), t: +window.__livingEnterpriseIntro!.state().elapsed.toFixed(2) }; });
      console.log(`[intro] ${name} at ${pose.t} s, camera ${pose.p.join(", ")}, fov ${pose.fov}`);
      const check = await page.evaluate(() => JSON.parse(JSON.stringify(window.__le_floorCheck!())) as { violations: unknown[] });
      expect(check.violations, name).toEqual([]);
    }
    expect(errors).toEqual([]);
  });
});
