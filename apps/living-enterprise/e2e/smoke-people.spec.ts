/**
 * People and teams in a real browser (Demo Mode, SwiftShader): the pod legend and team chips, people
 * in the roster, one person leading many digital workers, and what Live Mode leaves out. Split out of
 * smoke.spec.ts (stage 6A); helpers in e2e/helpers/shell.ts.
 */
import { expect, test } from "@playwright/test";
import { box, enter, expectNothingSimulated, expectNotClipped, switchToLiveMode } from "./helpers/shell";

test("the legend is always on the Living Office, one team chip per lead moves the camera to the lead, and Live Mode has none", async ({ page }) => {
  test.setTimeout(180_000);
  await enter(page, "/office");
  const teams = await page.evaluate(() => {
    const s = window.__livingEnterpriseStore!.getState();
    return s.humans.map((h) => ({ id: h.id, role: h.role.vi, n: s.workers.filter((w) => w.supervisorId === h.id).length })).filter((h) => h.n > 0);
  });
  // Persons who lead a team: the front desk at reception (R-22) leads nobody and has no chip.
  const leads = await page.evaluate(() => { const s = window.__livingEnterpriseStore!.getState(); return s.humans.filter((h) => s.workers.some((w) => w.supervisorId === h.id)).length; });
  test.skip(teams.length === 0, "this cast assigns no supervisors");
  const legend = page.getByTestId("pod-legend");
  await expect(legend).toBeVisible();
  for (const kind of ["human", "ai", "automation", "lead"]) await expect(legend.locator(`[data-legend="${kind}"]`)).toBeVisible();
  await expect(legend).toContainText(/1 người phụ trách cả đội|1 person leads a whole team/);
  await expectNotClipped(legend);
  // Readable: the review measured the legend at about 10 px.
  expect(await legend.evaluate((el) => parseFloat(getComputedStyle(el).fontSize))).toBeGreaterThanOrEqual(11);
  const strip = page.getByTestId("pod-strip");
  await expect(strip).toBeVisible();
  const chips = strip.locator('[data-testid^="pod-h"]');
  await expect(chips).toHaveCount(teams.length);
  // Stage 5: one chip per person on the floor (ten on the current cast), read from the store, never typed.
  expect(teams.length).toBe(leads);
  for (const team of teams) await expect(page.getByTestId(`pod-${team.id}`)).toHaveText(new RegExp(`${team.role} · ${team.n} nhân viên số`));
  // Nothing pushed off screen by the row: the chip row and the panel toggle end inside the viewport, and every chip
  // is reachable: with ten teams the row scrolls (Stage 5), so each chip is scrolled to before it is measured.
  const viewportW = page.viewportSize()!.width;
  const row = await box(page.getByTestId("pod-chips"));
  expect(row.x + row.width).toBeLessThanOrEqual(viewportW - 12);
  for (const chip of await chips.all()) { await chip.scrollIntoViewIfNeeded(); const b = await box(chip); expect(b.x + b.width).toBeLessThanOrEqual(viewportW - 12); }
  await chips.first().scrollIntoViewIfNeeded();
  const toggle = await box(page.getByTestId("panel-toggle"));
  expect(toggle.x + toggle.width).toBeLessThanOrEqual(viewportW - 8);
  // The band the scene keeps nameplates out of: from the KPI strip's bottom edge, over the gap and both rows, full width.
  const kpi = await box(page.getByTestId("kpi-bar"));
  const band = await box(strip);
  const chipsRow = await box(page.getByTestId("pod-chips"));
  expect(band.y).toBeCloseTo(kpi.y + kpi.height, 0);
  expect(band.y + band.height).toBeGreaterThanOrEqual(chipsRow.y + chipsRow.height - 1);
  expect(band.x + band.width).toBeGreaterThanOrEqual(viewportW - 12 - 1);
  await page.screenshot({ path: "test-results/shell-round/legend-strip-1440.png" });
  // A chip: camera to the person at the head, their card open with the team on it.
  const lead = teams[0];
  await page.getByTestId(`pod-${lead.id}`).click();
  await expect.poll(() => page.evaluate(() => { const c = window.__livingEnterpriseStore!.getState().camera; return `${c.preset}:${c.workerId}`; })).toBe(`worker-closeup:${lead.id}`);
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog.getByTestId("human-team").getByRole("button")).toHaveCount(lead.n);
  await expect(page.getByTestId(`pod-${lead.id}`)).toHaveAttribute("aria-pressed", "true");
  await page.screenshot({ path: "test-results/shell-round/legend-strip-lead-open-1440.png" });
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  // Live Mode shows none of this (also asserted in jsdom, src/ui/shell/PodStrip.test.tsx), on the real page:
  // no people, no pods, no work packets or handoff bubbles, every KPI N/A, and the app stays mounted.
  await switchToLiveMode(page);
  await expectNothingSimulated(page);
  // Back to Demo Mode: the legend and the team chips return.
  await page.evaluate(() => window.__livingEnterpriseStore!.getState().setMode("demo"));
  await expect(legend).toBeVisible();
  await expect(chips).toHaveCount(teams.length);
});

test("people share the roster, with a simple card and no metrics", async ({ page }) => {
  await enter(page, "/colleagues");
  const count = await page.evaluate(() => window.__livingEnterpriseStore!.getState().humans.length);
  test.skip(count === 0, "no human colleagues in this roster");
  const panel = page.getByTestId("colleagues-panel");
  await panel.getByRole("button", { name: /^(Nhân viên|Employees)$/ }).click();
  const rows = panel.locator('[data-testid^="human-h"]');
  await expect(rows).toHaveCount(count);
  await expect(panel.locator('[data-testid^="colleague-w"]')).toHaveCount(0);
  await rows.first().getByRole("button", { name: /^(Mở hồ sơ|Open profile of) / }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog.getByTestId("human-illustrative")).toBeVisible();
  await expect(dialog.getByRole("tab")).toHaveCount(0);
  await expect(dialog).not.toContainText("$");
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
});

test("one person leads many digital workers: card to worker, worker to card, roster by person", async ({ page }) => {
  test.setTimeout(180_000);
  await enter(page, "/colleagues");
  const lead = await page.evaluate(() => {
    const s = window.__livingEnterpriseStore!.getState();
    const led = s.humans.map((h) => ({ id: h.id, team: s.workers.filter((w) => w.supervisorId === h.id).map((w) => w.id) })).filter((h) => h.team.length > 0);
    return led.sort((a, b) => b.team.length - a.team.length)[0] ?? null;
  });
  test.skip(lead === null, "this cast assigns no supervisors yet");
  if (!lead) return;
  await expect(page.getByTestId("relation-illustrative")).toHaveCount(1);
  await expect(page.locator(`[data-testid^="team-"][data-testid$="${lead.id}"]`).first()).toBeAttached();

  // Open the person through the store: a row may sit below the fold of the roster.
  await page.evaluate((id) => window.__livingEnterpriseStore!.getState().selectWorker(id), lead.id);
  const team = page.getByTestId("human-team");
  await expect(team).toBeVisible();
  await expect(team.getByRole("button")).toHaveCount(lead.team.length);
  await page.getByTestId(`team-worker-${lead.team[0]}`).click();
  await expect(page.getByRole("dialog").getByTestId("glance-supervisor")).toBeVisible();
  await page.getByTestId("open-supervisor").click();
  await expect(page.getByTestId("human-team")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toBeHidden();
});
