/**
 * Executive God Mode in a real browser (Demo Mode, SwiftShader WebGL): the executive opens the command
 * bar with `/`, gives the hero mission, the AI Coordinator mobilises the team, the camera follows the
 * workflow, the office waits for the executive's approval, and the run ends. Phases are read from the
 * store through the dev handle (`window.__livingEnterpriseStore`), in order. Captures land under
 * test-results/command/.
 */
import { expect, test, type Page } from "@playwright/test";
import { mkdir, writeFile } from "node:fs/promises";
import { collectErrors, enter, VIEWPORTS, type Box } from "./helpers/shell";

/**
 * Captures land in test-results/command/ as asked, and in the repo's gitignored tmp/ too: Playwright
 * empties test-results/ at the start of every run, and other slices run their specs in parallel.
 */
const CAPTURE_DIRS = ["test-results/command", "../../tmp/le-hero-r2/command"];
async function shot(page: Page, name: string, width: number): Promise<void> {
  const png = await page.screenshot();
  for (const dir of CAPTURE_DIRS) {
    await mkdir(dir, { recursive: true });
    await writeFile(`${dir}/${name}-${width}.png`, png);
  }
}

const bottomOf = (b: Box) => b.y + b.height;
/** `inner` lies whole inside `outer` (1 px tolerance for sub-pixel layout). */
function within(inner: Box, outer: Box): boolean {
  return inner.x >= outer.x - 1 && inner.y >= outer.y - 1 && inner.x + inner.width <= outer.x + outer.width + 1 && bottomOf(inner) <= bottomOf(outer) + 1;
}
/** The whole roll call is on screen: inside the card's visible box (not scrolled out) and above the timeline bar. */
async function expectRollCallInView(page: Page, viewport: { width: number; height: number }): Promise<void> {
  const [card, rollCall, timeline] = await Promise.all(["mobilisation", "roll-call", "timeline-bar"].map((id) => page.getByTestId(id).boundingBox()));
  expect(card && rollCall && timeline, "mobilisation, roll-call and timeline-bar must all be on screen").toBeTruthy();
  if (!card || !rollCall || !timeline) return;
  expect(within(rollCall, card), `roll call ${JSON.stringify(rollCall)} is scrolled out of the card ${JSON.stringify(card)}`).toBe(true);
  expect(bottomOf(card), "the card runs under the timeline bar").toBeLessThanOrEqual(timeline.y);
  expect(within(card, { x: 0, y: 0, ...viewport }), "the card leaves the viewport").toBe(true);
}

type Phase = "idle" | "briefing" | "planning" | "mobilizing" | "running" | "done";
declare global { interface Window { __lePhases?: Phase[] } }

/** Record every commission phase from now on, in order. */
async function recordPhases(page: Page): Promise<void> {
  await page.evaluate(() => {
    window.__lePhases = [];
    window.__livingEnterpriseStore!.subscribe((s) => s.commission.phase, (p) => { window.__lePhases!.push(p); });
  });
}
const phases = (page: Page) => page.evaluate(() => window.__lePhases ?? []);
const state = (page: Page) => page.evaluate(() => {
  const s = window.__livingEnterpriseStore!.getState();
  return { phase: s.commission.phase, workerIds: s.commission.workerIds, preset: s.camera.preset, panelOpen: s.panelOpen, autoPilot: s.autoPilot, playback: s.playback, tMs: s.tMs, open: s.commandBar.open, held: s.commandBar.heldPlayback };
});

for (const viewport of VIEWPORTS) {
  test(`the executive gives the hero mission from the stage at ${viewport.width}×${viewport.height}`, async ({ page }) => {
    test.setTimeout(300_000);
    const errors = collectErrors(page);
    await page.setViewportSize(viewport);
    await enter(page, "/office");

    // The entry on the stage, with its first-time hint; `/` opens the composer over the office.
    const pill = page.getByTestId("command-pill");
    await expect(pill).toBeVisible({ timeout: 30_000 });
    // The pill gives work (owner 2026-11-08: asking is in the "Thêm" menu).
    await expect(pill).toContainText(/Giao việc|Give work/);
    await expect(pill).not.toContainText(/Hỏi|Ask/);
    // The first-time hint lasts 12 s of wall clock: on software rendering the pill may arrive after it.
    const hintSeen = await page.getByTestId("command-hint").isVisible();
    await shot(page, "command-pill", viewport.width);
    await recordPhases(page);
    await page.keyboard.press("/");
    const composer = page.getByTestId("command-composer");
    await expect(composer).toBeVisible({ timeout: 15_000 });
    if (hintSeen) await expect(page.getByTestId("command-hint")).toBeHidden();
    const hero = await page.evaluate(() => {
      const s = window.__livingEnterpriseStore!.getState();
      const m = s.missions[0];
      const requested = m.events.find((e) => e.type === "approval.requested")!;
      const decided = m.events.find((e) => e.type === "approval.decided")!;
      return { id: m.id, prompt: m.prompt.vi, durationMs: m.durationMs, requestedAt: requested.t, decidedAt: decided.t, stepId: "stepId" in decided ? decided.stepId : "" };
    });
    const input = page.getByTestId("command-input");
    await input.fill("");
    await input.fill(hero.prompt);
    await expect(page.getByTestId("scenario-map")).toContainText(/^(Kịch bản|Scenario): /);
    // One scenario at a time: the office dims behind the words, and the composer stands whole above the timeline.
    const scrimEl = page.getByTestId("command-scrim");
    await expect(scrimEl).toBeVisible();
    await expect.poll(() => scrimEl.evaluate((el) => getComputedStyle(el).opacity), { timeout: 5_000 }).toBe("1");
    {
      const [card, timeline] = await Promise.all([composer.boundingBox(), page.getByTestId("timeline-bar").boundingBox()]);
      expect(card && timeline && bottomOf(card) <= timeline.y, `composer ${JSON.stringify(card)} runs under the timeline ${JSON.stringify(timeline)}`).toBe(true);
      expect(card && within(card, { x: 0, y: 0, ...viewport }), "the composer leaves the viewport").toBe(true);
    }
    await shot(page, "command-bar", viewport.width);

    // Hand it to the team: follow camera, panel closed, attract loop off, briefing on the stage.
    await page.getByTestId("command-start").click();
    await expect(composer).toBeHidden();
    await expect(page.getByTestId("command-scrim")).toBeHidden();
    const after = await state(page);
    expect(after.preset).toBe("follow-workflow");
    expect(after.panelOpen).toBe(false);
    expect(after.autoPilot).toBe(false);
    expect(after.playback).toBe("running");
    expect(["briefing", "planning", "mobilizing"]).toContain(after.phase);
    const mobilisation = page.getByTestId("mobilisation");
    await expect(mobilisation).toBeVisible({ timeout: 15_000 });
    await expect(page.getByTestId("mobilisation-prompt")).toHaveText(hero.prompt);

    // The coordinator decomposes, then calls the team one by one: capture mid roll call.
    await expect(mobilisation).toHaveAttribute("data-phase", "mobilizing", { timeout: 60_000 });
    const rollCall = page.getByTestId("roll-call");
    await expect(rollCall).toBeVisible();
    await expect.poll(async () => (await state(page)).workerIds.length, { timeout: 30_000 }).toBeGreaterThanOrEqual(2);
    const lit = await rollCall.locator('[data-summoned="true"]').count();
    expect(lit).toBeGreaterThanOrEqual(1);
    // The plan has folded into step marks; the whole roll call is on screen, above the timeline, nothing cut.
    await expect(page.getByTestId("mobilisation-plan-folded")).toBeVisible();
    await expect(page.getByTestId("plan-line")).toHaveCount(0);
    await expectRollCallInView(page, viewport);
    expect(await rollCall.locator(".truncate").count()).toBe(0);
    await shot(page, "command-roll-call", viewport.width);

    // The sequence collapses into the strip and the office runs.
    const strip = page.getByTestId("command-bar");
    await expect(strip).toBeVisible({ timeout: 60_000 });
    await expect(strip).toHaveAttribute("data-phase", "running");
    await expect(page.getByTestId("command-status")).toContainText(/Đội ngũ đang làm việc|The team is at work/);
    await expect(page.getByTestId("right-panel")).toBeHidden();
    expect((await state(page)).workerIds.length).toBeGreaterThanOrEqual(2);

    // Executive in the loop: the run reaches its gate and waits. Forward seek keeps the commission; faster
    // playback keeps software rendering within budget.
    await page.evaluate(({ t }) => { const s = window.__livingEnterpriseStore!.getState(); s.setSpeed(16); s.seek(t); }, { t: hero.requestedAt });
    await expect(page.getByTestId("command-status")).toContainText(/Đang chờ anh\/chị duyệt|Waiting for your approval/, { timeout: 90_000 });
    await expect(page.getByTestId("approve-step")).toBeVisible();
    await expect.poll(async () => (await state(page)).tMs, { timeout: 60_000 }).toBe(hero.decidedAt - 1);
    await page.waitForTimeout(1500);
    expect((await state(page)).tMs, "the mission moved past the gate without a decision").toBe(hero.decidedAt - 1);
    await shot(page, "command-approval-wait", viewport.width);
    await page.getByTestId("command-approve").click();
    await expect.poll(async () => (await state(page)).tMs, { timeout: 60_000 }).toBeGreaterThan(hero.decidedAt);
    await expect(page.getByTestId("command-approve")).toBeHidden();

    // To the end: finished, done, and the phases came in order.
    await page.evaluate((t) => window.__livingEnterpriseStore!.getState().seek(t), hero.durationMs);
    await expect.poll(async () => (await state(page)).phase, { timeout: 30_000 }).toBe("done");
    expect((await state(page)).playback).toBe("finished");
    expect(await phases(page)).toEqual(["briefing", "planning", "mobilizing", "running", "done"]);
    // The shell's Value Reveal owns the end: while it is on the stage the strip stays away; it is back once the executive continues.
    await expect(page.getByTestId("value-reveal")).toBeVisible({ timeout: 30_000 });
    await expect(strip).toBeHidden();
    await expect(pill).toBeHidden();
    await shot(page, "command-done-under-reveal", viewport.width);
    const cont = page.getByTestId("reveal-continue");
    await expect(cont).toBeEnabled({ timeout: 30_000 });
    await cont.click();
    await expect(page.getByTestId("value-reveal")).toBeHidden({ timeout: 15_000 });
    await expect(strip).toBeVisible();
    await expect(page.getByTestId("command-status")).toContainText(/Nhiệm vụ hoàn tất|Mission complete/);
    expect(await strip.locator(".truncate").count()).toBe(0);
    await shot(page, "command-done", viewport.width);

    // Time Travel: scrubbing back shows the recorded run; the mobilisation never plays again.
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().seek(30_000));
    expect((await state(page)).phase).toBe("idle");
    await expect(mobilisation).toBeHidden();
    await expect(strip).toBeHidden();
    await expect(pill).toBeVisible();
    expect(await phases(page)).toEqual(["briefing", "planning", "mobilizing", "running", "done", "idle"]);
    expect(errors.filter((e) => !/WebGL|GPU|swiftshader/i.test(e))).toEqual([]);
  });
}

for (const viewport of VIEWPORTS) {
  test(`the header's "Thêm" menu stands over the KPI and team strips: every item takes the pointer (${viewport.width}×${viewport.height})`, async ({ page }) => {
    test.setTimeout(120_000);
    await page.setViewportSize(viewport);
    // Every layer on ("detail"): the KPI strip and the team strip lie under the menu's items.
    await enter(page, "/office");
    await expect(page.getByTestId("kpi-bar")).toBeVisible({ timeout: 30_000 });
    await page.getByTestId("more-button").click();
    const menu = page.getByTestId("more-menu");
    await expect(menu).toBeVisible();
    await expect.poll(() => menu.evaluate((el) => getComputedStyle(el).opacity), { timeout: 5_000 }).toBe("1");
    const covered = await page.evaluate(() => [...document.querySelectorAll('[data-testid^="more-item-"]')].flatMap((el) => {
      const r = el.getBoundingClientRect();
      const top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
      return el.contains(top) ? [] : [`${el.getAttribute("data-testid")} under ${top?.closest("[data-testid]")?.getAttribute("data-testid") ?? top?.tagName}`];
    }));
    expect(covered).toEqual([]);
    expect(await menu.locator('[role^="menuitem"]').count()).toBe(6);
    await page.keyboard.press("Escape");
    await expect(menu).toHaveCount(0);
  });
}

test("Mission Control opens the same stage bar; ⌘K works; a field keeps its slash", async ({ page }) => {
  test.setTimeout(180_000);
  await enter(page, "/mission");
  await expect(page.getByTestId("mission-control")).toBeVisible();
  // Idle or already running under the attract loop: either way the panel's action is the stage bar.
  await expect(page.getByTestId("mission-composer")).toHaveCount(0);
  await page.getByTestId("open-command-bar").click();
  const composer = page.getByTestId("command-composer");
  await expect(composer).toBeVisible({ timeout: 15_000 });
  // Typing a slash inside the composer stays a slash.
  const input = page.getByTestId("command-input");
  await input.fill("a/b");
  await expect(input).toHaveValue("a/b");
  await page.keyboard.press("Escape");
  await expect(composer).toBeHidden();
  await page.keyboard.press("ControlOrMeta+k");
  await expect(composer).toBeVisible();
  // A template chip fills the words; the scenario line names it.
  const second = await page.evaluate(() => window.__livingEnterpriseStore!.getState().missions[1]);
  await page.getByTestId(`command-template-${second.id}`).click();
  await expect(input).toHaveValue(second.prompt.vi);
  await expect(page.getByTestId("scenario-map")).toContainText(second.title.vi);
  await page.getByTestId("command-close").click();
  await expect(composer).toBeHidden();
});

test("Live Mode: the bar only asks (R-19), says giving work is off, and nothing is written or simulated", async ({ page }) => {
  test.setTimeout(120_000);
  const crashes: string[] = [];
  page.on("pageerror", (e) => crashes.push(e.message));
  // Read-only for the whole test: nothing that writes leaves the page (HEAD / OPTIONS probes read nothing back
  // to the platform), and every request to the BFF is a GET.
  const writes: string[] = [];
  page.on("request", (r) => {
    const m = r.method();
    if (!["GET", "HEAD", "OPTIONS"].includes(m) || (r.url().includes("/bff/") && m !== "GET")) writes.push(`${m} ${r.url()}`);
  });
  await enter(page, "/office");
  await expect(page.getByTestId("command-pill")).toBeVisible({ timeout: 30_000 });
  // R-28: a Demo beat on screen when Live starts is gone within 100 ms (it is derived from the mode, not timed out).
  await page.evaluate(() => { const s = window.__livingEnterpriseStore!.getState(); s.setReducedMotion(false); s.reset(); s.startMission(s.missions[0].id); });
  const beat = page.getByTestId("mission-beat");
  await expect(beat).toBeVisible({ timeout: 15_000 });
  const prompt = (await page.getByTestId("beat-prompt").textContent()) ?? "";
  expect(prompt.length).toBeGreaterThan(10);
  const left = await page.evaluate(async (words) => {
    const t0 = performance.now();
    window.__livingEnterpriseStore!.getState().setMode("live");
    // The switch itself re-projects the office and re-renders the app in one blocking task: time from its end,
    // when the store says Live and React has committed.
    const t1 = performance.now();
    // Shown = in the DOM and rendered (a host hidden with display:none renders nothing), or its words on screen.
    const shown = () => {
      const el = document.querySelector('[data-testid="mission-beat"], [data-testid="value-reveal"]') as HTMLElement | null;
      return (el !== null && el.checkVisibility()) || document.body.innerText.includes(words);
    };
    // Poll the DOM every few ms, not per (slow) frame.
    while (shown() && performance.now() - t1 < 100) await new Promise((r) => setTimeout(r, 5));
    return { ms: performance.now() - t1, switchMs: t1 - t0, shown: shown() };
  }, prompt);
  console.log(`[live-switch] setMode("live") took ${Math.round(left.switchMs)} ms; Demo beat gone ${Math.round(left.ms)} ms after it`);
  expect(left.shown, `the Demo beat was still on screen ${Math.round(left.ms)} ms after Live started`).toBe(false);
  expect(left.ms).toBeLessThanOrEqual(100);
  await page.waitForTimeout(1000);
  await expect(beat).toHaveCount(0);
  // A floor without people has no pods (src/demo/pods.ts); switching to Live Mode must not unmount the app.
  expect(crashes, crashes.join("\n")).toEqual([]);
  // Live cannot give work: no pill on the stage. Asking opens from the "Thêm" menu, which says why it only asks.
  await expect(page.getByTestId("command-pill")).toHaveCount(0);
  await page.getByTestId("more-button").click();
  const askItem = page.getByTestId("more-item-ask");
  await expect(askItem).not.toHaveAttribute("aria-disabled", "true");
  await expect(askItem).toContainText(/chỉ hỏi được.*không giao việc|only ask.*no work is given/);
  // It opens the composer for questions: empty field, no scripted mission to pick, and it says Live is read-only.
  await askItem.click();
  const composer = page.getByTestId("command-composer");
  await expect(composer).toBeVisible({ timeout: 15_000 });
  await expect(composer).toContainText(/chỉ đọc: hỏi được, không giao việc|read-only: you can ask, not give work/);
  await expect(page.getByTestId("command-input")).toHaveValue("");
  await expect(page.locator('[data-testid^="command-template-"]')).toHaveCount(0);
  // Words that give work are refused in so many words, and no mission starts.
  await page.getByTestId("command-input").fill("Đối soát toàn bộ hoá đơn tuần này");
  await expect(composer).toHaveAttribute("data-route", "mission");
  await expect(page.getByTestId("scenario-map")).toContainText(/chỉ hỏi được, không giao việc|only ask, not give work/);
  await page.getByTestId("command-start").click();
  await expect(composer).toBeHidden();
  await expect(page.getByTestId("ask-answer")).toHaveAttribute("data-ask-kind", "unknown");
  await expect(page.getByTestId("ask-text")).toContainText(/chỉ hỏi được, không giao việc|only ask, not give work/);
  await expect(page.getByTestId("mobilisation")).toBeHidden();
  await expect(page.getByTestId("command-bar")).toBeHidden();
  const s = await page.evaluate(() => { const st = window.__livingEnterpriseStore!.getState(); return { phase: st.commission.phase, playback: st.playback }; });
  expect(s).toEqual({ phase: "idle", playback: "idle" });
  await page.waitForTimeout(1000);
  expect(writes, writes.join("\n")).toEqual([]);
  await page.evaluate(() => window.__livingEnterpriseStore!.getState().setMode("demo"));
});

test("opening the composer holds the attract loop (one scenario at a time); closing it unused resumes the loop", async ({ page }) => {
  test.setTimeout(180_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await enter(page, "/office");
  await expect(page.getByTestId("command-pill")).toBeVisible({ timeout: 30_000 });
  // The attract loop starts the office by itself a few seconds after the intro.
  await expect.poll(async () => { const s = await state(page); return s.autoPilot && s.playback === "running"; }, { timeout: 60_000 }).toBe(true);
  await expect(page.getByTestId("timeline-status")).toContainText(/Đang chạy|Running/);
  await page.keyboard.press("/");
  await expect(page.getByTestId("command-composer")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByTestId("command-scrim")).toBeVisible();
  await expect(page.getByTestId("command-hold")).toContainText(/Đang chờ nhiệm vụ mới|Waiting for a new mission/);
  const held = await state(page);
  expect(held.playback).toBe("paused");
  expect(held.held).toBe("running");
  expect(held.autoPilot).toBe(true);
  // The timeline no longer says the office is running while the executive composes.
  await expect(page.getByTestId("timeline-status")).not.toContainText(/Đang chạy|Running/);
  await page.waitForTimeout(1500);
  expect((await state(page)).tMs, "the office moved while the composer was open").toBe(held.tMs);
  await shot(page, "command-attract-held", 1440);
  // Closed without a mission: the loop goes on where it stood.
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("command-composer")).toBeHidden();
  await expect(page.getByTestId("command-scrim")).toBeHidden();
  const resumed = await state(page);
  expect(resumed.playback).toBe("running");
  expect(resumed.autoPilot).toBe(true);
  expect(resumed.held).toBeNull();
  expect(resumed.phase).toBe("idle");
  await expect.poll(async () => (await state(page)).tMs, { timeout: 15_000 }).toBeGreaterThan(held.tMs);
  // A click beside the composer closes it too.
  await page.keyboard.press("/");
  await expect(page.getByTestId("command-scrim")).toBeVisible();
  expect((await state(page)).playback).toBe("paused");
  await page.getByTestId("command-scrim").click({ position: { x: 40, y: 400 } });
  await expect(page.getByTestId("command-composer")).toBeHidden();
  expect((await state(page)).playback).toBe("running");
});

for (const viewport of VIEWPORTS) {
  test(`Presentation act 3 at ${viewport.width}×${viewport.height}: the words are typed into the bar, handed over, the team mobilises, the card keeps clear`, async ({ page }) => {
    test.setTimeout(240_000);
    const full = viewport.width === 1440;
    await page.setViewportSize(viewport);
    await enter(page, "/office");
    await recordPhases(page);
    await page.getByRole("button", { name: /Trình chiếu|Present/ }).first().click();
    await expect(page.getByTestId("presentation-mode")).toBeVisible();
    // Outside act 3 the stage shows no command surface.
    await expect(page.getByTestId("command-pill")).toBeHidden();
    await page.getByTestId("presentation-next").click();
    await page.getByTestId("presentation-next").click();
    const composer = page.getByTestId("command-composer");
    await expect(composer).toBeVisible({ timeout: 15_000 });
    // No scrim in the show: the presentation card and the detail panel stay readable.
    await expect(page.getByTestId("command-scrim")).toBeHidden();
    const hero = await page.evaluate(() => window.__livingEnterpriseStore!.getState().missions[0].prompt.vi);
    // The words are typed out, then the beat hands them to the team.
    await expect(page.getByTestId("command-input")).toHaveValue(hero, { timeout: 30_000 });
    await expect(page.getByTestId("mobilisation")).toBeVisible({ timeout: 30_000 });
    expect((await state(page)).preset).toBe("follow-workflow");
    // The detail panel stays beside the stage in the show, so the plan is read as it forms.
    await expect(page.getByTestId("mission-progress")).toBeVisible({ timeout: 15_000 });
    // The presentation card sits clear of the chrome and of the command surfaces.
    const overlaps = (a: Box, b: Box) => a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
    await expect.poll(async () => {
      const card = await page.getByTestId("presentation-chrome").boundingBox();
      const ids = ["kpi-bar", "timeline-bar", "right-panel", "nav-rail", "command-stage"];
      const boxes = await Promise.all(ids.map((id) => page.getByTestId(id).boundingBox()));
      if (!card) return -1;
      return boxes.filter((b) => b && b.width > 0 && overlaps(card, b)).length;
    }, { timeout: 15_000 }).toBe(0);
    // Nothing overflows the viewport at this size: the presentation card and, during the roll call, the whole mobilisation card.
    const chrome = await page.getByTestId("presentation-chrome").boundingBox();
    expect(chrome && within(chrome, { x: 0, y: 0, ...viewport }), `presentation card ${JSON.stringify(chrome)} leaves the viewport`).toBe(true);
    await expect(page.getByTestId("mobilisation")).toHaveAttribute("data-phase", "mobilizing", { timeout: 60_000 });
    await expect.poll(async () => (await state(page)).workerIds.length, { timeout: 30_000 }).toBeGreaterThanOrEqual(2);
    await expectRollCallInView(page, viewport);
    await shot(page, "command-presentation", viewport.width);
    if (!full) {
      await page.keyboard.press("Escape");
      await expect(page.getByTestId("presentation-mode")).toBeHidden();
      return;
    }
    // The strip follows in act 3; the next act shows no command surface and the bar is closed.
    await expect(page.getByTestId("command-bar")).toBeVisible({ timeout: 90_000 });
    await page.getByTestId("presentation-next").click();
    await expect(page.getByTestId("command-bar")).toBeHidden();
    await expect(composer).toBeHidden();
    await page.keyboard.press("Escape");
    await expect(page.getByTestId("presentation-mode")).toBeHidden();
    expect((await state(page)).open).toBe(false);
    expect((await phases(page)).slice(0, 4)).toEqual(["briefing", "planning", "mobilizing", "running"]);
  });
}
