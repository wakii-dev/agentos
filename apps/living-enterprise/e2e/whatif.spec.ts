/**
 * "Thử nếu như" and "Hai tương lai" in a real browser (spec R-25, R-26), opened from the header's "Thêm" menu (owner
 * 2026-11-08: off the main screen). Demo, Accounting's 2 000 invoices: the
 * What-If reads today's team against the assumed team in two columns, the forecast label never goes away, every
 * assumption is listed with its value, "Vượt ngân sách" shows when the cost passes the budget. "Xem hai tương lai"
 * splits the office: left "Hiện tại", right "Mô phỏng dự báo" with exactly Δ extra desks and people drawn by
 * instancing, within 300 draw calls, the scrubber runs both futures ahead, Esc returns to one camera at the default
 * frame's draw calls (± 2) with nothing left in the scene. Live (fake BFF): N/A where the platform has nothing,
 * "theo giả định" once the table is filled, GET only. One capture per state in the repo's gitignored tmp/r3/forecast/.
 */
import { expect, test, type Page, type Request, type Route } from "@playwright/test";
import { mkdir, writeFile } from "node:fs/promises";
import { collectErrors, enter, switchToLiveMode } from "./helpers/shell";
import { glLane } from "./helpers/glLane";

const CAPTURE_DIR = "../../tmp/r3/forecast";
async function shot(page: Page, name: string): Promise<void> {
  await mkdir(CAPTURE_DIR, { recursive: true });
  await writeFile(`${CAPTURE_DIR}/${name}.png`, await page.screenshot());
}

const run = <T,>(page: Page, fn: string) => page.evaluate(`(() => { const s = window.__livingEnterpriseStore.getState(); return (${fn})(s); })()`) as Promise<T>;
const split = (page: Page) => page.evaluate(() => window.__le_scene!.split);

/** Draw calls over `frames` rendered frames (median), from the scene's own per-frame counters (R-30). */
async function drawCalls(page: Page, frames = 40): Promise<number> {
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
  return [...calls].sort((a, b) => a - b)[Math.floor(calls.length / 2)];
}

async function fps(page: Page, ms: number): Promise<number> {
  return page.evaluate((ms) => new Promise<number>((done) => {
    let n = 0;
    const t0 = performance.now();
    const tick = (now: number) => { n++; if (now - t0 < ms) requestAnimationFrame(tick); else done((n * 1000) / (now - t0)); };
    requestAnimationFrame(tick);
  }), ms);
}

/** The hero mission holds still at its start: Finance has its 2 000 invoices and the 17:30 close ahead (R-27). */
async function hero(page: Page): Promise<number> {
  await run(page, `(s) => { s.setAutoPilot(false); s.selectMission("m_today"); s.seek(0); s.pause(); }`);
  return run<number>(page, `(s) => s.workers.filter((w) => w.department === "finance" && w.baseState !== "OFFLINE").length`);
}

/** Opens a secondary feature from the header's "Thêm" menu (owner 2026-11-08: off the main screen); the menu closes. */
async function openFromMore(page: Page, id: string): Promise<void> {
  const menu = page.getByTestId("more-menu");
  if (!(await menu.isVisible())) await page.getByTestId("more-button").click();
  const item = page.getByTestId(`more-item-${id}`);
  await expect(item).not.toHaveAttribute("aria-disabled", "true");
  await item.click();
  await expect(menu).toHaveCount(0);
}

/** "Thử nếu như" from the menu: the Economy view, the What-If section open. */
async function whatIfFromMenu(page: Page): Promise<void> {
  await openFromMore(page, "whatIf");
  await expect(page).toHaveURL(/\/economy$/);
}

async function openWhatIf(page: Page) {
  const section = page.getByTestId("economy-what-if");
  await expect(section).toBeVisible({ timeout: 30_000 });
  if (!(await section.evaluate((el) => (el as HTMLDetailsElement).open))) await section.locator("summary").click();
  await expect(page.getByTestId("what-if-columns")).toBeVisible({ timeout: 15_000 });
  await section.evaluate((el) => el.scrollIntoView({ block: "start" }));
  return section;
}

test.describe.configure({ mode: "serial" });

test("Demo: two columns, the forecast label always on, every assumption, the limits and 'Vượt ngân sách'", async ({ page }) => {
  test.setTimeout(180_000);
  const errors = collectErrors(page);
  await enter(page, "/office", { display: "watch" });
  const n0 = await hero(page);
  await whatIfFromMenu(page);
  const section = await openWhatIf(page);
  await page.getByTestId("what-if-scope").selectOption("finance");
  await expect(page.getByTestId("what-if-forecast-label")).toHaveText("Mô phỏng dự báo, không phải kết quả thực tế");
  await expect(page.getByTestId("what-if-now-head")).toHaveText("Hiện tại");
  await expect(page.getByTestId("what-if-next-head")).toHaveText("Giả định");
  // Every assumption on screen with its value and unit: at least four.
  const values = await section.getByTestId("what-if-assumption-value").allTextContents();
  expect(values.filter((v) => v !== "N/A").length).toBeGreaterThanOrEqual(4);
  await expect(page.getByTestId("what-if-assumption-B")).toContainText(/2\.000 hoá đơn/);
  await expect(page.getByTestId("what-if-assumption-sla")).toContainText("17:30");
  // Today's team misses the 17:30 close; two more digital workers meet it.
  await expect(page.getByTestId("what-if-now-sla")).toHaveText(/^Trễ hạn 17:30 · xong 17:4\d$/);
  await page.getByTestId("what-if-workers").fill(String(n0 + 2));
  await expect(page.getByTestId("what-if-next-workers")).toContainText("(+2)");
  await expect(page.getByTestId("what-if-next-sla")).toHaveText(/^Kịp 17:30 · xong 17:[0-2]\d$/);
  expect(await run(page, `(s) => s.whatIf`)).toMatchObject({ groupId: "finance", workers: n0 + 2 });
  await shot(page, "1-whatif-demo");

  // A budget below the assumed team's cost: "Vượt ngân sách".
  await page.getByTestId("what-if-budget").fill("0");
  await expect(page.getByTestId("what-if-over-budget")).toHaveText(/^Vượt ngân sách/);
  await shot(page, "2-whatif-over-budget");
  // The limits: never more than 3 × n0, capacity 0.5–2 ×.
  await page.getByTestId("what-if-capacity").fill("2");
  await expect(page.getByTestId("what-if-next-capacity")).toHaveText("×2");
  await expect(page.getByTestId("what-if-workers")).toHaveAttribute("max", String(3 * n0));

  // The DEMO switch is off (its default, R6-6): every DEMO badge is hidden, the forecast label is not.
  await expect(section.getByTestId("demo-badge")).toHaveCount(0);
  await expect(page.getByTestId("what-if-forecast-label")).toBeVisible();
  expect(errors, errors.join("\n")).toEqual([]);
});

test("Two futures: split in half, exactly Δ extra desks and people, ≤ 300 draw calls, the scrubber, Esc back to one camera", async ({ page }) => {
  test.setTimeout(300_000);
  const errors = collectErrors(page);
  await enter(page, "/office", { display: "watch" });
  const n0 = await hero(page);
  // A fixed render profile (Smooth): on "auto" the performance monitor changes tier on its own, and with it
  // the draw calls, so a before/after comparison would measure the monitor, not the split. And a still office
  // (reduced motion): at the desk people pick up a page, a phone or a coffee on the wall clock (humanRig
  // `deskHabit`), each prop one more draw call while it is in hand, so two frames a minute apart differ by a few
  // calls at the same mission time with nothing left behind (final gate, M2: 152 → 149). Still, the comparison
  // measures only what the split leaves.
  await run(page, `(s) => { s.setQuality("smooth"); s.setReducedMotion(true); s.setCameraPreset("executive-overview"); }`);
  await page.waitForTimeout(4_000);
  const oneCamera = await drawCalls(page);

  // From the What-If, as an executive would (the "Thêm" menu, then the section): the panel steps aside, the
  // department is framed in both halves.
  await whatIfFromMenu(page);
  await hero(page);
  await expect(page.getByTestId("office-canvas")).toHaveAttribute("data-render-tier", "smooth");
  await openWhatIf(page);
  await page.getByTestId("what-if-scope").selectOption("finance");
  await page.getByTestId("what-if-workers").fill(String(n0 + 2));
  await page.getByTestId("what-if-split").click();
  const overlay = page.getByTestId("forecast-split");
  await expect(overlay).toHaveAttribute("data-split", "on");
  await expect(page.getByTestId("split-now-title")).toHaveText("Hiện tại");
  await expect(page.getByTestId("split-next-title")).toHaveText("Mô phỏng dự báo");
  await expect(page.getByTestId("split-forecast-label")).toContainText("Mô phỏng dự báo, không phải kết quả thực tế");
  expect(await run(page, `(s) => ({ panel: s.panelOpen, department: s.camera.department ?? null })`)).toEqual({ panel: false, department: "finance" });
  await expect.poll(() => split(page), { timeout: 15_000 }).toEqual({ on: true, extraDesks: 2, extraPeople: 2 });
  await expect(page.getByTestId("nameplate-layer")).toBeHidden();
  // Floor integrity (e2e/floors.spec.ts' rule): the extra desks are tagged with their floor and sit inside it.
  const floors = await page.evaluate(() => {
    const scene = window.__livingEnterpriseScene!;
    const extra = scene.getObjectByName("parallel-extra");
    return { violations: window.__le_floorCheck!().violations, floor: extra?.userData.floor ?? null };
  });
  expect(floors).toEqual({ violations: [], floor: 2 });
  await expect(page.getByTestId("split-next-sla")).toContainText(/Kịp 17:30/);
  await expect(page.getByTestId("split-now-sla")).toContainText(/Trễ hạn 17:30/);
  await page.waitForTimeout(3_000);
  const twoCameras = await drawCalls(page);
  console.log(`[whatif] draw calls: one camera ${oneCamera}, split ${twoCameras}`);
  expect(twoCameras, "R-26 target: the split within 300 draw calls").toBeLessThanOrEqual(300);
  await shot(page, "3-split");

  // The future scrubber: both backlogs move by the §Design formula, today's team further behind.
  const at0 = await page.getByTestId("split-next-backlog-value").textContent();
  await page.getByTestId("split-scrubber").fill("10");
  await expect(page.getByTestId("split-days")).toHaveText("10 ngày làm việc");
  await expect(page.getByTestId("split-next-backlog-value")).not.toHaveText(at0 ?? "");
  await shot(page, "4-split-day10");

  // Esc: one camera again, the panel back, nothing of the simulated half left in the scene.
  await page.keyboard.press("Escape");
  await expect(overlay).toHaveCount(0);
  expect(await run(page, `(s) => ({ split: s.split, panel: s.panelOpen })`)).toEqual({ split: false, panel: true });
  await expect.poll(() => split(page)).toEqual({ on: false, extraDesks: 0, extraPeople: 0 });
  expect(await page.evaluate(() => !!window.__livingEnterpriseScene!.getObjectByName("parallel-extra"))).toBe(false);
  await expect(page.getByTestId("nameplate-layer")).toBeAttached();
  // Back on the default frame, the draw calls are the default frame's.
  await run(page, `(s) => { s.setPanelOpen(false); s.setCameraPreset("executive-overview"); }`);
  await page.waitForTimeout(4_000);
  const after = await drawCalls(page);
  console.log(`[whatif] draw calls after closing: ${after} (before ${oneCamera})`);
  expect(Math.abs(after - oneCamera), `after ${after} vs before ${oneCamera}`).toBeLessThanOrEqual(2);
  expect(errors, errors.join("\n")).toEqual([]);
});

test("Two futures hold 45 fps in Smooth (Mượt), the R-30 hard gate", async ({ page }) => {
  test.setTimeout(180_000);
  test.skip(glLane() === "swiftshader", "SwiftShader is software WebGL: its frame rate says nothing about a real machine");
  await enter(page, "/office", { display: "watch" });
  const n0 = await hero(page);
  await run(page, `(s) => { s.setQuality("smooth"); s.openWhatIf({ groupId: "finance", workers: ${n0 + 2}, capacity: 1, budgetUsd: 100000 }); s.setSplit(true); }`);
  await expect.poll(() => split(page), { timeout: 15_000 }).toEqual({ on: true, extraDesks: 2, extraPeople: 2 });
  await expect(page.getByTestId("office-canvas")).toHaveAttribute("data-render-tier", "smooth");
  await page.waitForTimeout(4_000);
  const measured = await fps(page, 5_000);
  const calls = await drawCalls(page);
  console.log(`[whatif] Smooth with the split: ${measured.toFixed(1)} fps, ${calls} draw calls`);
  expect(measured).toBeGreaterThanOrEqual(45);
  expect(calls).toBeLessThanOrEqual(300);
  await shot(page, "5-split-smooth");
});

// ── Live, fake BFF (the pattern of e2e/live-feed.spec.ts) ─────────────────────────────────────────

const NOW = Date.now();
const iso = (msAgo: number) => new Date(NOW - msAgo).toISOString();
const ROSTER = [
  { worker_id: "w-fin", display_name: "Thanh Hà", job_role: { id: "r1", name: "Đối soát" }, org_unit: { id: "o1", slug: "tai-chinh", name: "Tài chính", path: [] }, status: "active", delegation_level: 2, workflows: [{ id: "wf_fin", name: "Đối soát hoá đơn" }], usage: { runs_30d: 40, ok_rate: 0.9, last_run_at: null }, open_issues: 0 },
];
const SUMMARY = { window: { from: "2026-10-09", to: "2026-11-08" }, cost_value: { cost_usd: 12.5, input_tokens: 1000, output_tokens: 500, hours_saved: null, value_usd: null, net_value_usd: null, roi_ratio: null } };
const RUNS = [{ run_id: "run-a", workflow_id: "wf_fin", status: "running", started_at: iso(5 * 60_000), finished_at: null }];

async function fakeBff(page: Page): Promise<Request[]> {
  const requests: Request[] = [];
  page.on("request", (r) => { if (r.url().includes("/bff/")) requests.push(r); });
  await page.route("**/bff/api/**", async (route: Route) => {
    const path = new URL(route.request().url()).pathname.replace(/^\/bff\/api/, "");
    const json = (body: unknown) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
    if (path === "/workers") return json({ items: ROSTER, next_cursor: null, has_more: false });
    if (path === "/metrics/value/summary") return json(SUMMARY);
    if (path === "/v2/runs") return json({ items: RUNS, page: 1, page_size: 100, total: RUNS.length });
    if (path === "/approvals") return json([]);
    if (path === "/runs/stream") return; // an idle stream
    return route.fulfill({ status: 404, body: "" });
  });
  return requests;
}

test("Live: N/A where the platform has no number, 'theo giả định' once the table fills it, GET only", async ({ page }) => {
  test.setTimeout(180_000);
  const requests = await fakeBff(page);
  await enter(page, "/office", { display: "watch" });
  await switchToLiveMode(page);
  await expect.poll(() => run<number>(page, `(s) => s.workers.length`), { timeout: 20_000 }).toBe(1);
  await whatIfFromMenu(page);
  await openWhatIf(page);
  await expect(page.getByTestId("what-if-live-note")).toBeVisible();
  await expect(page.getByTestId("what-if-forecast-label")).toBeVisible();
  // q and A are not on the platform: throughput, clearing time and payback are N/A, and nothing is invented.
  for (const id of ["throughput", "clear"]) {
    await expect(page.getByTestId(`what-if-now-${id}`)).toHaveText("N/A");
    await expect(page.getByTestId(`what-if-next-${id}`)).toHaveText("N/A");
  }
  await expect(page.getByTestId("what-if-payback")).toContainText("N/A");
  await expect(page.getByTestId("what-if-next-sla")).toHaveText("Chưa có mục tiêu SLA");
  await expect(page.getByTestId("what-if-row-cost").getByTestId("estimated-label")).toBeVisible();
  await expect(page.getByTestId("what-if-assumption-q")).toContainText("N/A");
  await shot(page, "6-live-na");

  // The table gives the team cost, the setup cost and the SLA target: tagged "theo giả định · bản n · ngày".
  await run(page, `(s) => s.saveAssumptions({ enteredByRole: "Giám đốc Tài chính", slaTarget: { finance: "17:00" }, delayRatePerHourUsd: {}, teamCostUsdPerMonth: { finance: 600 }, setupCostUsdPerWorker: 900 })`);
  await expect(page.getByTestId("what-if-row-cost").getByTestId("assumed-label")).toHaveText(/^theo giả định · bản \d+ · \d{4}-\d\d-\d\d$/, { timeout: 10_000 });
  await expect(page.getByTestId("what-if-now-cost")).toHaveText("$600");
  await expect(page.getByTestId("what-if-assumption-S").getByTestId("assumed-label")).toBeVisible();
  await expect(page.getByTestId("what-if-next-sla")).toHaveText("N/A");
  await shot(page, "7-live-assumed");

  expect(requests.length).toBeGreaterThan(3);
  for (const r of requests) {
    expect(r.method(), r.url()).toBe("GET");
    expect(r.postData(), r.url()).toBeNull();
  }
});
