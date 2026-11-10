/**
 * The Value Reveal in a real browser (Demo Mode, SwiftShader): the end of a mission takes the stage,
 * fits it at both sizes, shows its evidence, and hands the value to the KPI strip. Split out of
 * smoke.spec.ts (stage 6A); helpers in e2e/helpers/shell.ts.
 */
import { expect, test, type Locator } from "@playwright/test";
import { REVEAL_COUNT_MS } from "../src/ui/shell/reveal/timing";
import { box, dismissReveal, enter, expectNotClipped, money, stoppedMissionId, VIEWPORTS } from "./helpers/shell";

test("mission runs deterministically, the Value Reveal has the stage at the end, then the KPI strip absorbs the value and the HUD keeps the record", async ({ page }) => {
  test.setTimeout(180_000);
  await enter(page, "/mission", { demoLabels: true });
  // Started as the executive would, through the store (the Mission Control surface is being reworked
  // by another slice; this test is about what happens at the end). Finding a successful mission scrubs
  // others to their end, which the strip records like any completion: let that landing settle first.
  await page.evaluate(() => {
    const store = window.__livingEnterpriseStore!;
    const s = store.getState();
    const ok = s.missions.find((m) => { s.selectMission(m.id); store.getState().seek(m.durationMs); const snap = store.getState().snapshot; return snap.failedSteps === 0 && snap.completedSteps === m.steps.length; })!;
    store.getState().startMission(ok.id);
  });
  await expect(page.getByTestId("kpi-value")).not.toHaveAttribute("data-landing", "true", { timeout: 20_000 });
  // The period's value before this run: the strip's own number, whole dollars.
  const periodBefore = Number((await page.getByTestId("kpi-value-value").textContent())!.replace(/\D/g, ""));
  expect(periodBefore).toBeGreaterThan(0);
  // The instruction appears on the stage, then who takes it. It is brief: under load it may be gone by now.
  const beat = page.getByTestId("mission-beat");
  if (await beat.isVisible()) await expect(beat.getByTestId("beat-prompt")).not.toBeEmpty();
  // Taking over the transport switches the attract loop off.
  await expect(page.getByTestId("autopilot-chip")).toBeHidden();
  // Scrub to the end: the mission finishes and the reveal takes the stage.
  const scrubber = page.getByTestId("scrubber");
  await scrubber.focus();
  await page.keyboard.press("End");
  const reveal = page.getByTestId("value-reveal");
  await expect(reveal).toBeVisible({ timeout: 15_000 });
  await expect(reveal).toHaveAttribute("data-phase", "completed");
  const outcome = await page.evaluate(() => {
    const s = window.__livingEnterpriseStore!.getState();
    const m = s.missions.find((x) => x.id === s.missionId)!;
    return { value: m.estimatedValueUsd, hours: m.manualEffortHours - m.humanEffortHours, steps: m.steps.length };
  });
  // The chrome steps back as a whole (rail included) while the reveal has the stage.
  const dimmable = page.getByTestId("chrome-dimmable");
  await expect(dimmable).toHaveAttribute("data-dimmed", "true");
  await expect(dimmable).toHaveAttribute("inert", "");
  expect(await dimmable.evaluate((el) => !!el.querySelector('[data-testid="nav-rail"]')), "rail outside the dimmed chrome").toBe(true);
  // The headline counts up to the exact number; under it the contrast it is read against (cost → value, ×N,
  // from the real numbers); the day's total, "estimated" and the DEMO badge are one footnote, below the figures;
  // the cost adds up on screen, at most two decimals, and $0 AI says why; every step left evidence.
  await expect(reveal.getByTestId("reveal-value")).toHaveText(money(outcome.value), { timeout: 15_000 });
  await expectNotClipped(reveal.getByTestId("reveal-value"));
  const costTotal = Number((await reveal.getByTestId("reveal-cost-total").textContent())!.replace(/[^\d.,]/g, "").replace(",", "."));
  const multiple = reveal.getByTestId("reveal-multiple");
  if (costTotal > 0 && outcome.value / costTotal >= 2) {
    await expect(multiple).toBeVisible();
    await expect(multiple).toContainText(money(outcome.value));
    await expect(multiple.getByTestId("reveal-multiple-times")).toHaveText(new RegExp(`^×${Math.round(outcome.value / costTotal).toLocaleString("en-US").replace(/,/g, "[.,]")}$`));
    await expectNotClipped(multiple);
  } else await expect(multiple).toHaveCount(0);
  const footnote = reveal.getByTestId("reveal-footnote");
  await expect(footnote.getByTestId("reveal-period-total")).toContainText(money(periodBefore + outcome.value));
  await expect(footnote).toContainText(/Ước tính|Estimated/);
  await expect(footnote.getByTestId("demo-badge")).toBeVisible();
  const headlineBox = await box(reveal.getByTestId("reveal-value"));
  expect((await box(footnote)).y, "footnote above the figures").toBeGreaterThan(headlineBox.y + headlineBox.height);
  // "Ước tính" left the headline: the eyebrow over the number is the plain label.
  expect(await reveal.getByTestId("reveal-value").evaluate((el) => el.previousElementSibling?.textContent ?? "")).not.toMatch(/Ước tính|Estimated/);
  const periodShown = (await footnote.getByTestId("reveal-period-total").textContent())!.match(/\$[\d.,]+/)![0];
  await expect(reveal.getByTestId("reveal-hours")).toContainText(new RegExp(`${Math.floor(outcome.hours)}([.,]\\d)?h`));
  for (const id of ["reveal-cost-ai", "reveal-cost-infra", "reveal-cost-total", "reveal-steps", "reveal-approvers", "reveal-outcome"]) await expect(reveal.getByTestId(id)).toBeVisible();
  for (const id of ["reveal-cost-ai", "reveal-cost-infra", "reveal-cost-total"]) await expect(reveal.getByTestId(id)).not.toHaveText(/[.,]\d{3}/);
  const aiCost = (await reveal.getByTestId("reveal-cost-ai").textContent()) ?? "";
  if (aiCost.startsWith("$0")) expect(aiCost).toMatch(/^\$0 \((mô hình tự vận hành|self-hosted)\)$/);
  await expect(reveal.locator('[data-testid^="evidence-"]')).toHaveCount(outcome.steps);
  // One number at a time: no HUD record while the reveal holds the stage, and the strip has not moved yet.
  await expect(page.getByTestId("mission-hud-value")).toBeHidden();
  await expect(page.getByTestId("kpi-value")).not.toHaveAttribute("data-landing", "true");
  await expect(page.getByTestId("kpi-value-value")).toHaveText(money(periodBefore));
  // Tiếp tục: the chrome comes back, the value tile counts up to the new total and says what arrived...
  await dismissReveal(page);
  await expect(dimmable).toHaveAttribute("data-dimmed", "false");
  await expect(page.getByTestId("kpi-value")).toHaveAttribute("data-landing", "true", { timeout: 15_000 });
  await expect(page.getByTestId("kpi-value-label")).toHaveText(/vừa ghi nhận|just recorded/);
  await expect(page.getByTestId("kpi-value-label")).toContainText(money(outcome.value));
  await expectNotClipped(page.getByTestId("kpi-value-label"));
  // ...and once the count-up is over (its duration is code, not a guess) the strip reads exactly the number
  // the reveal announced — no frame short of it, however slow the renderer.
  await page.waitForTimeout(REVEAL_COUNT_MS + 250);
  expect(await page.getByTestId("kpi-value-value").textContent()).toBe(periodShown);
  await expect(page.getByTestId("kpi-value-value")).toHaveText(money(periodBefore + outcome.value));
  await expectNotClipped(page.getByTestId("kpi-value-value"));
  await page.screenshot({ path: "test-results/shell-round/kpi-settled-1440.png" });
  // ...then the record on the HUD, with the cost reconciled there too.
  const value = page.getByTestId("mission-hud-value");
  await expect(value).toBeVisible({ timeout: 30_000 });
  for (const id of ["hud-saved", "hud-tokens", "hud-cost-total", "hud-success"]) await expect(value.getByTestId(id)).toBeVisible();
  await expect(value).toContainText(money(outcome.value));
  // One derivation: the pill, the HUD and the chips tell the same story at the end.
  await expect(page.getByTestId("timeline-status")).toHaveText(/Hoàn tất|Completed/);
  await expect(page.locator('[data-step-status="running"]')).toHaveCount(0);
  await expect(value).toContainText(new RegExp(`${Math.floor(outcome.hours)}([.,]\\d)?h`));
  // Scrubbing back past the end and forward again does not replay the moment, and does not count the value twice.
  await page.evaluate(() => { const s = window.__livingEnterpriseStore!.getState(); s.seek(s.missions.find((m) => m.id === s.missionId)!.durationMs / 2); });
  await expect(value).toBeHidden();
  await page.evaluate(() => { const s = window.__livingEnterpriseStore!.getState(); s.seek(s.missions.find((m) => m.id === s.missionId)!.durationMs); });
  await expect(value).toBeVisible();
  await expect(reveal).toBeHidden();
  await expect(page.getByTestId("kpi-value-value")).toHaveText(money(periodBefore + outcome.value));
  // Reset returns to the start: progress is back at step 0 and the record is gone; the period keeps what it recorded.
  await page.getByRole("button", { name: /Đặt lại|Reset/ }).first().click();
  await expect(scrubber).toHaveValue("0");
  await expect(value).toBeHidden();
  await expect(page.getByTestId("kpi-value-value")).toHaveText(money(periodBefore + outcome.value));
});

/** Every evidence card is either whole inside the row or whole outside it: never cut by the row's edge. */
async function expectWholeCards(reveal: Locator): Promise<void> {
  const cut = await reveal.evaluate((el) => {
    const row = el.querySelector('[data-testid="reveal-evidence-scroller"]')!.getBoundingClientRect();
    return Array.from(el.querySelectorAll('[data-testid^="evidence-"]')).flatMap((card) => {
      const r = card.getBoundingClientRect();
      const inside = r.left >= row.left - 1 && r.right <= row.right + 1;
      const outside = r.right <= row.left + 1 || r.left >= row.right - 1;
      return inside || outside ? [] : [`${card.getAttribute("data-testid")} ${Math.round(r.left)}–${Math.round(r.right)} in ${Math.round(row.left)}–${Math.round(row.right)}`];
    });
  });
  expect(cut, "evidence cards cut by the row's edge").toEqual([]);
}

/** Every evidence card is wholly inside the row's box, horizontally and vertically: nothing to page to. */
async function expectAllCardsInView(reveal: Locator): Promise<void> {
  const out = await reveal.evaluate((el) => {
    const row = el.querySelector('[data-testid="reveal-evidence-scroller"]')!.getBoundingClientRect();
    return Array.from(el.querySelectorAll('[data-testid^="evidence-"]')).flatMap((card) => {
      const r = card.getBoundingClientRect();
      const inside = r.left >= row.left - 1 && r.right <= row.right + 1 && r.top >= row.top - 1 && r.bottom <= row.bottom + 1;
      return inside ? [] : [`${card.getAttribute("data-testid")} ${Math.round(r.left)},${Math.round(r.top)}–${Math.round(r.right)},${Math.round(r.bottom)}`];
    });
  });
  expect(out, "evidence cards not all on screen").toEqual([]);
}

test("at 1440×900 a six-step mission shows all six evidence cards at once, without paging", async ({ page }) => {
  test.setTimeout(180_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await enter(page, "/office");
  const picked = await page.evaluate(() => {
    const store = window.__livingEnterpriseStore!;
    const s = store.getState();
    const six = s.missions.find((m) => { s.selectMission(m.id); store.getState().seek(m.durationMs); const snap = store.getState().snapshot; return m.steps.length === 6 && snap.failedSteps === 0 && snap.completedSteps === 6; });
    if (!six) return null;
    s.selectMission(six.id);
    store.getState().startMission(six.id);
    store.getState().seek(six.durationMs);
    return six.id;
  });
  test.skip(picked === null, "no six-step successful mission in this cast");
  const reveal = page.getByTestId("value-reveal");
  await expect(reveal).toHaveAttribute("data-phase", "completed", { timeout: 15_000 });
  await expect(page.getByTestId("reveal-continue")).toBeEnabled({ timeout: 30_000 });
  await expect(reveal.locator('[data-testid^="evidence-"]')).toHaveCount(6);
  await expect(reveal.getByTestId("reveal-evidence-row")).toHaveAttribute("data-paged", "false");
  await expect(reveal.getByTestId("reveal-evidence-row")).toHaveAttribute("data-rows", "2");
  await expect(reveal.getByTestId("reveal-scroll-controls")).toHaveCount(0);
  await expectAllCardsInView(reveal);
  // And the card itself still fits the stage: nothing scrolls inside it.
  expect(await reveal.evaluate((el) => el.scrollHeight - el.clientHeight), "reveal taller than its box").toBeLessThanOrEqual(1);
  const bar = await box(page.getByTestId("timeline-bar"));
  const card = await box(reveal);
  expect(card.y + card.height, "reveal over the timeline").toBeLessThanOrEqual(bar.y);
  await page.screenshot({ path: "test-results/shell-round/reveal-six-cards-1440.png" });
  await dismissReveal(page);
});

for (const viewport of VIEWPORTS) {
  test(`the Value Reveal fits the free stage at ${viewport.width}×${viewport.height}, with scrollable evidence`, async ({ page }) => {
    test.setTimeout(180_000);
    await page.setViewportSize(viewport);
    await enter(page, "/office");
    const steps = await page.evaluate(() => {
      const store = window.__livingEnterpriseStore!;
      const s = store.getState();
      // The successful mission with the most steps: the widest evidence row there is.
      const ok = s.missions.filter((m) => { s.selectMission(m.id); store.getState().seek(m.durationMs); const snap = store.getState().snapshot; return snap.failedSteps === 0 && snap.completedSteps === m.steps.length; });
      const m = ok.sort((a, b) => b.steps.length - a.steps.length)[0]!;
      s.selectMission(m.id);
      store.getState().startMission(m.id);
      store.getState().seek(m.durationMs);
      return m.steps.length;
    });
    const reveal = page.getByTestId("value-reveal");
    await expect(reveal).toHaveAttribute("data-phase", "completed", { timeout: 15_000 });
    await expect(page.getByTestId("reveal-continue")).toBeEnabled({ timeout: 30_000 });
    // Inside the viewport, under the header, clear of the timeline, nothing cut. The chrome under it is dimmed.
    const card = await box(reveal);
    const header = await box(page.getByTestId("header"));
    const bar = await box(page.getByTestId("timeline-bar"));
    expect(card.x).toBeGreaterThanOrEqual(0);
    expect(card.x + card.width).toBeLessThanOrEqual(viewport.width);
    expect(card.y, "reveal over the header").toBeGreaterThanOrEqual(header.y + header.height);
    expect(card.y + card.height, "reveal over the timeline").toBeLessThanOrEqual(bar.y);
    // Full stage, not a corner card: most of the width between the rail and the edge, and the headline is big.
    expect(card.width, "reveal too narrow for the stage").toBeGreaterThanOrEqual(Math.min(1120, viewport.width - 72 - 12) - 2);
    expect((await box(reveal.getByTestId("reveal-value"))).height, "headline not large").toBeGreaterThanOrEqual(64);
    await expect(page.getByTestId("chrome-dimmable")).toHaveAttribute("data-dimmed", "true");
    for (const id of ["reveal-value", "reveal-title", "reveal-period-total", "reveal-cost", "reveal-approvers"]) await expectNotClipped(reveal.getByTestId(id));
    const overflow = await reveal.evaluate((el) => el.scrollHeight - el.clientHeight);
    expect(overflow, "reveal taller than its box").toBeLessThanOrEqual(1);
    // The evidence row: every step. On a tall stage (≥ 800 px) the cards stack in two rows so all of them are on
    // screen; otherwise whole cards only (as many as fit, snapping by one), more by ‹ ›.
    const scroller = reveal.getByTestId("reveal-evidence-scroller");
    await expect(reveal.locator('[data-testid^="evidence-"]')).toHaveCount(steps);
    await expectWholeCards(reveal);
    const row = reveal.getByTestId("reveal-evidence-row");
    if (viewport.height >= 800) {
      await expect(row).toHaveAttribute("data-paged", "false");
      await expectAllCardsInView(reveal);
    }
    // No fade over the cards either: a faded whole card read as a cropped one in review.
    expect(await scroller.evaluate((el) => getComputedStyle(el).maskImage)).toBe("none");
    const fit = await scroller.evaluate((el) => ({ sw: el.scrollWidth, cw: el.clientWidth }));
    const controls = reveal.getByTestId("reveal-scroll-controls");
    if (fit.sw > fit.cw + 1) {
      // More cards than the row shows: a visible way to them, and it moves the row by whole cards.
      await expect(controls).toBeVisible();
      await controls.getByRole("button", { name: /Xem các bước tiếp|Show more steps/ }).click();
      await expect.poll(() => scroller.evaluate((el) => el.scrollLeft), { timeout: 10_000 }).toBeGreaterThan(0);
      // Smooth scrolling: wait until the row has settled before measuring.
      let last = -1;
      await expect.poll(async () => { const now = await scroller.evaluate((el) => el.scrollLeft); const settled = now === last; last = now; return settled; }, { timeout: 10_000, intervals: [250] }).toBe(true);
      await expectWholeCards(reveal);
      await scroller.evaluate((el) => { el.scrollLeft = 0; });
    } else {
      await expect(controls).toBeHidden();
    }
    const cards = await reveal.locator('[data-testid^="evidence-"]').evaluateAll((els) => els.map((el) => el.getBoundingClientRect().width));
    expect(Math.max(...cards) - Math.min(...cards), "evidence cards squeezed").toBeLessThanOrEqual(1);
    await page.screenshot({ path: `test-results/shell-round/reveal-${viewport.width}.png` });
    // A card opens that worker's profile, above the reveal.
    const first = reveal.locator('[data-testid^="evidence-"]').first();
    await first.click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toBeHidden();
    // Tiếp tục brings the chrome back, where the value lands on the strip.
    await dismissReveal(page);
    await expect(page.getByTestId("chrome-dimmable")).toHaveAttribute("data-dimmed", "false");
    await expect(page.getByTestId("kpi-value")).toHaveAttribute("data-landing", "true", { timeout: 15_000 });
    await expect(page.getByTestId("mission-hud-value")).toBeVisible();
    await page.screenshot({ path: `test-results/shell-round/kpi-landing-${viewport.width}.png` });
  });
}

test("a mission that stopped reveals where and why, with no value and the evidence up to the failure", async ({ page }) => {
  test.setTimeout(180_000);
  await page.setViewportSize({ width: 1280, height: 720 });
  await enter(page, "/office");
  const id = await stoppedMissionId(page);
  test.skip(id === null, "no mission in this cast fails");
  const facts = await page.evaluate((missionId) => {
    const store = window.__livingEnterpriseStore!;
    store.getState().startMission(missionId!);
    const m = store.getState().missions.find((x) => x.id === missionId)!;
    store.getState().seek(m.durationMs);
    const snap = store.getState().snapshot;
    const ran = m.steps.filter((st) => snap.steps[st.id].status !== "pending").length;
    const failedAt = m.steps.findIndex((st) => snap.steps[st.id].status === "failed");
    return { total: m.steps.length, ran, failedAt, failedStepId: m.steps[failedAt].id, value: m.estimatedValueUsd };
  }, id);
  const reveal = page.getByTestId("value-reveal");
  await expect(reveal).toHaveAttribute("data-phase", "stopped", { timeout: 15_000 });
  await expect(reveal.getByTestId("reveal-stopped")).toHaveText(/Đã dừng|Stopped/);
  await expect(reveal.getByTestId("reveal-stopped-at")).toContainText(`${facts.failedAt + 1}/${facts.total}`);
  await expect(reveal.getByTestId("reveal-stopped-why")).not.toBeEmpty();
  await expect(reveal.getByTestId("reveal-no-value")).toBeVisible();
  await expect(reveal.getByTestId("reveal-value")).toHaveCount(0);
  await expect(reveal).not.toContainText(money(facts.value));
  await expect(reveal.getByTestId("reveal-cost-total")).toBeVisible();
  await expect(reveal.locator('[data-testid^="evidence-"]')).toHaveCount(facts.ran);
  const failedCard = reveal.getByTestId(`evidence-${facts.failedStepId}`);
  await expect(failedCard).toHaveAttribute("data-status", "failed");
  // The point of the story is on screen without scrolling: the row opens on the step that failed.
  const row = await box(reveal.getByTestId("reveal-evidence-scroller"));
  const failedBox = await box(failedCard);
  expect(failedBox.x, "failed card scrolled out to the left").toBeGreaterThanOrEqual(row.x - 1);
  expect(failedBox.x + failedBox.width, "failed card hidden to the right").toBeLessThanOrEqual(row.x + row.width + 1);
  await expectWholeCards(reveal);
  // Costs on the stopped variant: at most two decimals (the HUD's "$0,2667" was read as a glitch).
  for (const id of ["reveal-cost-ai", "reveal-cost-infra", "reveal-cost-total"]) await expect(reveal.getByTestId(id)).not.toHaveText(/[.,]\d{3}/);
  // Finding the stopped mission scrubbed the successful ones to their end, which the strip records: that
  // landing passes; this stopped run must not add one of its own.
  await expect(page.getByTestId("kpi-value")).not.toHaveAttribute("data-landing", "true", { timeout: 20_000 });
  await expect(page.getByTestId("reveal-continue")).toBeEnabled({ timeout: 30_000 });
  await page.screenshot({ path: "test-results/shell-round/reveal-stopped-1280.png" });
  const periodBefore = await page.getByTestId("kpi-value-value").textContent();
  await dismissReveal(page);
  await expect(page.getByTestId("mission-hud-stopped")).toBeVisible();
  await expect(page.getByTestId("mission-hud-value")).toBeHidden();
  // Nothing landed, nothing grew: a stopped run records no value.
  await expect(page.getByTestId("kpi-value")).not.toHaveAttribute("data-landing", "true");
  await expect(page.getByTestId("kpi-value-value")).toHaveText(periodBefore!);
  await expect(page.getByTestId("timeline-status")).toHaveText(/Đã dừng|Stopped/);
});
