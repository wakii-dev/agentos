/**
 * Enterprise X-Ray in a real browser (spec R-24, R-21; T-14). Demo: opened from the header's "Thêm" menu (owner
 * 2026-11-08: off the main screen; checked state, key X, Esc), the five lenses each with exactly one legend (scale, min–max, unit), one value card per department
 * equal to what the scene paints (`window.__le_scene.xray`), the glass thinned and the ceiling off, a click
 * flies to the department; the Bottleneck card lists the waits longest first, an approver's wait as a control
 * step (no error token), the approver by title. Draw calls: X-Ray ≤ the same view without it + 5. Floor
 * integrity holds with X-Ray on. Live (fake BFF, GET only): no table ⇒ the cost of waiting and the Cost lens
 * are N/A, the company cost is the platform's; the runs failing ⇒ every department N/A. One capture per state
 * lands in the repo's gitignored tmp/r3/xray/.
 */
import { expect, test, type Page, type Request, type Route } from "@playwright/test";
import { mkdir, writeFile } from "node:fs/promises";
import { collectErrors, enter, switchToLiveMode } from "./helpers/shell";

const CAPTURE_DIR = "../../tmp/r3/xray";
async function shot(page: Page, name: string): Promise<void> {
  await mkdir(CAPTURE_DIR, { recursive: true });
  await writeFile(`${CAPTURE_DIR}/${name}.png`, await page.screenshot());
}

const LENSES = ["wip", "backlog", "overload", "cost", "bottleneck"] as const;

/** Until the scene draws at least 8 frames a second (the first seconds compile shaders and upload the building). */
async function warm(page: Page): Promise<void> {
  await expect.poll(async () => {
    const a = await page.evaluate(() => window.__le_scene?.frame ?? 0);
    await page.waitForTimeout(1000);
    return (await page.evaluate(() => window.__le_scene?.frame ?? 0)) - a;
  }, { timeout: 60_000, intervals: [0] }).toBeGreaterThanOrEqual(8);
}

/**
 * The department cards on screen: none on another, none on the floating UI, a pod banner or a name tag
 * (the same obstacles the scene keeps them off), none clipped. Returns how many are placed.
 */
async function labelsClear(page: Page): Promise<number> {
  await page.waitForTimeout(800);
  const r = await page.evaluate(() => {
    const box = (el: Element) => { const b = el.getBoundingClientRect(); return { l: b.left, t: b.top, r: b.right, b: b.bottom, id: el.getAttribute("data-testid") ?? "" }; };
    const shown = (el: Element) => { const b = el.getBoundingClientRect(); return b.width > 0 && b.height > 0 && getComputedStyle(el).visibility !== "hidden"; };
    const labels = [...document.querySelectorAll('[data-testid^="xray-label-"]')].filter(shown).map(box);
    const sel = ['top-band', 'pod-strip', 'nav-rail', 'mission-hud', 'watch-card', 'xray-panel', 'xray-dock', 'command-pill-wrap'].map((id) => `[data-testid="${id}"]`).concat(['[data-testid^="pod-banner-"]', '[data-testid^="nameplate-"]:not([data-testid="nameplate-layer"])']).join(",");
    const others = [...document.querySelectorAll(sel)].filter(shown).map(box);
    const hit = (a: { l: number; t: number; r: number; b: number }, b: { l: number; t: number; r: number; b: number }) => a.l < b.r && a.r > b.l && a.t < b.b && a.b > b.t;
    const bad: string[] = [];
    labels.forEach((a, i) => {
      labels.slice(i + 1).forEach((b) => { if (hit(a, b)) bad.push(`${a.id} on ${b.id}`); });
      others.forEach((o) => { if (hit(a, o)) bad.push(`${a.id} on ${o.id}`); });
    });
    const clipped = [...document.querySelectorAll('[data-testid^="xray-label-"] span, [data-testid="xray-panel"] span, [data-testid="xray-panel"] dt, [data-testid="xray-panel"] dd')].filter((el) => el.scrollWidth > el.clientWidth + 1).map((el) => el.textContent);
    return { placed: labels.length, bad, clipped };
  });
  expect(r.bad, r.bad.join("\n")).toEqual([]);
  expect(r.clipped, `clipped: ${r.clipped.join(" | ")}`).toEqual([]);
  return r.placed;
}

const scene = (page: Page) => page.evaluate(() => window.__le_scene!.xray);
const calls = async (page: Page) => {
  const xs: number[] = [];
  for (let i = 0; i < 6; i++) { xs.push(await page.evaluate(() => window.__le_scene?.render?.calls ?? -1)); await page.waitForTimeout(150); }
  return Math.max(...xs);
};
/** Opacity of the floor in view's curtain-wall glass, and whether its ceiling is drawn. */
const look = (page: Page) => page.evaluate(() => {
  let glass = -1;
  let ceiling = false;
  window.__livingEnterpriseScene!.traverse((o) => {
    const m = o as unknown as { material?: { opacity: number } };
    let shown = true;
    for (let x: typeof o | null = o; x; x = x.parent) if (!x.visible) shown = false;
    if (!shown) return;
    if (o.name === "storey-2-shell-glass" && m.material) glass = m.material.opacity;
    if (o.name === "ceiling-2") ceiling = true;
  });
  return { glass, ceiling };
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

test("Demo X-Ray: button and keys, five lenses with one legend each, cards equal to the painted floor, draw calls ≤ +5, floors intact", async ({ page }) => {
  test.setTimeout(180_000);
  const errors = collectErrors(page);
  await enter(page, "/");
  await warm(page);
  await page.evaluate(() => { const s = window.__livingEnterpriseStore!.getState(); s.setAutoPilot(false); s.selectMission("m_today"); s.seek(60_000); s.pause(); });
  await page.waitForTimeout(1500);

  // The same view with and without X-Ray (through the store: no camera lift) for the draw-call budget.
  const before = await calls(page);
  const office = await look(page);
  await page.evaluate(() => window.__livingEnterpriseStore!.getState().setXray(true, "wip"));
  await expect.poll(() => look(page).then((l) => l.glass), { timeout: 10_000 }).toBeLessThan(office.glass * 0.35);
  const xrayCalls = await calls(page);
  expect(xrayCalls, `X-Ray ${xrayCalls} vs office ${before} draw calls`).toBeLessThanOrEqual(before + 5);
  expect((await look(page)).ceiling).toBe(false);
  await page.evaluate(() => window.__livingEnterpriseStore!.getState().setXray(false));
  await expect(page.getByTestId("xray-overlay")).toHaveCount(0);

  // The "Thêm" menu's item (owner 2026-11-08: X-Ray is off the main screen): labelled, checked state, opens the
  // overlay with its data attributes.
  await expect(page.getByTestId("xray-toggle"), "no X-Ray button on the main screen").toHaveCount(0);
  await page.getByTestId("more-button").click();
  const toggle = page.getByTestId("more-item-xray");
  await expect(toggle).toContainText(/Xuyên thấu|X-Ray/);
  await expect(toggle).toHaveAttribute("aria-checked", "false");
  await openFromMore(page, "xray");
  await page.getByTestId("more-button").click();
  await expect(toggle).toHaveAttribute("aria-checked", "true");
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("more-menu")).toHaveCount(0);
  const overlay = page.getByTestId("xray-overlay");
  await expect(overlay).toHaveAttribute("data-xray", "on");
  await expect(overlay).toHaveAttribute("data-xray-lens", "wip");
  await page.waitForTimeout(2500);
  expect(await labelsClear(page), "department cards placed over the floor").toBeGreaterThanOrEqual(3);
  await shot(page, "1-wip");

  for (const lens of LENSES) {
    await page.getByTestId(`xray-lens-${lens}`).click();
    await expect(overlay).toHaveAttribute("data-xray-lens", lens);
    await expect(page.getByTestId(`xray-lens-${lens}`)).toHaveAttribute("aria-checked", "true");
    // Exactly one legend, with its scale, min–max and unit.
    const legend = page.getByTestId("xray-legend");
    await expect(legend).toHaveCount(1);
    await expect(legend).toHaveAttribute("data-lens", lens);
    await expect(page.getByTestId("xray-legend-min")).not.toBeEmpty();
    await expect(page.getByTestId("xray-legend-max")).not.toBeEmpty();
    await expect(page.getByTestId("xray-legend-unit")).not.toBeEmpty();
    if (lens === "overload") await expect(legend).toHaveAttribute("data-max", "150");
    // What the cards say is what the scene paints (one number, R-28).
    await expect.poll(() => scene(page).then((x) => x.lens), { timeout: 5_000 }).toBe(lens);
    await page.waitForTimeout(600);
    const painted = await scene(page);
    const card = await page.getByTestId("xray-label-finance").getAttribute("data-value");
    expect(card === "na" ? null : Number(card)).toBeCloseTo(painted.values.finance ?? NaN, 0);
    expect(Object.keys(painted.values).length).toBeGreaterThanOrEqual(9);
    await labelsClear(page);
    if (lens !== "wip") await shot(page, `${LENSES.indexOf(lens) + 1}-${lens}`);
  }
  // The executive space has no digital worker: N/A, neutral, never a scale colour.
  await expect(page.getByTestId("xray-rank-executive")).toHaveAttribute("data-value", "na");

  // Floor integrity with X-Ray on: every new object on its floor, nothing on a hidden floor.
  const check = await page.evaluate(() => { const r = window.__le_floorCheck!(); return { violations: r.violations }; });
  expect(check.violations).toEqual([]);

  // Bottleneck: the department with the longest wait; its waits longest first; approver's wait = control step.
  const ranked = page.locator('[data-testid^="xray-rank-"]');
  const first = (await ranked.first().getAttribute("data-testid"))!.replace("xray-rank-", "");
  await ranked.first().click();
  await expect(page.getByTestId("xray-detail")).toHaveAttribute("data-group", first);
  await expect.poll(() => page.evaluate(() => window.__livingEnterpriseStore!.getState().camera.department ?? null)).toBe(first);
  const waits = page.getByTestId("xray-wait");
  await expect(waits.first()).toBeVisible();
  const ms = (await waits.evaluateAll((els) => els.map((e) => Number(e.getAttribute("data-wait-ms")))));
  expect(ms).toEqual([...ms].sort((a, b) => b - a));
  const approval = page.locator('[data-testid="xray-wait"][data-kind="approval"]');
  if (await approval.count()) {
    await expect(approval.first()).toContainText(/bước kiểm soát/);
    expect(await approval.first().evaluate((el) => /\b(text|bg|border)-(status-)?err\b/.test(el.outerHTML))).toBe(false);
  }
  await expect(page.getByTestId("xray-detail-wait-cost")).not.toBeEmpty();
  await page.waitForTimeout(2000);
  await labelsClear(page);
  await shot(page, "6-bottleneck-detail");

  // Finance (the 2 000 invoices): click its card on the floor ⇒ the camera goes there, its backlog in the card.
  await page.getByTestId("xray-back").click();
  await page.getByTestId("xray-lens-backlog").click();
  await page.waitForTimeout(2500);
  await page.getByTestId("xray-label-finance").click();
  await expect.poll(() => page.evaluate(() => window.__livingEnterpriseStore!.getState().focusedDepartment)).toBe("finance");
  await expect(page.getByTestId("xray-detail-value")).toContainText(/[1-9][.,]?\d{3}/);
  await page.waitForTimeout(2500);
  await labelsClear(page);
  await shot(page, "7-finance-backlog");

  // Esc leaves; X brings it back; X leaves again.
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("xray-overlay")).toHaveCount(0);
  await page.keyboard.press("x");
  await expect(page.getByTestId("xray-overlay")).toHaveAttribute("data-xray", "on");
  await page.keyboard.press("x");
  await expect(page.getByTestId("xray-overlay")).toHaveCount(0);
  expect(errors.filter((e) => !/favicon|models\/worker\.glb/.test(e))).toEqual([]);
});

// ---------------------------------------------------------------- Live (fake BFF)

const NOW = Date.now();
const iso = (msAgo: number) => new Date(NOW - msAgo).toISOString();
const MIN = 60_000;
const ROSTER = [
  { worker_id: "w-fin", display_name: "Thanh Hà", job_role: { id: "r1", name: "Đối soát" }, org_unit: { id: "o1", slug: "tai-chinh", name: "Tài chính", path: [] }, status: "active", delegation_level: 2, workflows: [{ id: "wf_fin", name: "Đối soát hoá đơn" }], usage: { runs_30d: 40, ok_rate: 0.9, last_run_at: null }, open_issues: 0 },
  { worker_id: "w-hr", display_name: "Minh Anh", job_role: { id: "r2", name: "Tuyển dụng" }, org_unit: { id: "o2", slug: "nhan-su", name: "Nhân sự", path: [] }, status: "active", delegation_level: 1, workflows: [{ id: "wf_hr", name: "Sàng lọc hồ sơ" }], usage: { runs_30d: 10, ok_rate: 1, last_run_at: null }, open_issues: 0 },
];
const SUMMARY = { window: { from: "2026-10-09", to: "2026-11-08" }, cost_value: { cost_usd: 12.5, input_tokens: 1000, output_tokens: 500, hours_saved: null, value_usd: null, net_value_usd: null, roi_ratio: null } };
const RUNS = [
  { run_id: "run-a", workflow_id: "wf_fin", status: "running", started_at: iso(5 * MIN), finished_at: null },
  { run_id: "run-b", workflow_id: "wf_fin", status: "awaiting_approval", started_at: iso(40 * MIN), finished_at: null },
];
const APPROVALS = [{ approval_id: "ap-1", run_id: "run-b", step_id: "s1", approver_role: "Kế toán trưởng", status: "pending", created_at: iso(30 * MIN) }];

async function fakeBff(page: Page, fail: Record<string, number> = {}): Promise<Request[]> {
  const requests: Request[] = [];
  page.on("request", (r) => { if (r.url().includes("/bff/")) requests.push(r); });
  await page.route("**/bff/api/**", async (route: Route) => {
    const path = new URL(route.request().url()).pathname.replace(/^\/bff\/api/, "");
    if (fail[path]) return route.fulfill({ status: fail[path], body: "" });
    const json = (body: unknown) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
    if (path === "/workers") return json({ items: ROSTER, next_cursor: null, has_more: false });
    if (path === "/metrics/value/summary") return json(SUMMARY);
    if (path === "/v2/runs") return json({ items: RUNS, page: 1, page_size: 100, total: RUNS.length });
    if (path === "/approvals") return json(APPROVALS);
    if (path === "/runs/stream") return;
    return route.fulfill({ status: 404, body: "" });
  });
  return requests;
}

async function liveXray(page: Page, fail: Record<string, number> = {}): Promise<Request[]> {
  const requests = await fakeBff(page, fail);
  await enter(page, "/");
  await switchToLiveMode(page);
  await expect.poll(() => page.evaluate(() => window.__livingEnterpriseStore!.getState().liveFeed !== null), { timeout: 20_000 }).toBe(true);
  await openFromMore(page, "xray");
  await expect(page.getByTestId("xray-overlay")).toHaveAttribute("data-xray", "on");
  return requests;
}

test("Live X-Ray, no assumption table: cost of waiting and the Cost lens are N/A, the company cost is the platform's; GET only", async ({ page }) => {
  test.setTimeout(150_000);
  const requests = await liveXray(page);
  // In progress is measured: Finance has one running run.
  await expect(page.getByTestId("xray-rank-finance")).toHaveAttribute("data-value", "1");
  // Bottleneck: the approval wait is known (30 min), its cost N/A without a table rate.
  await page.getByTestId("xray-lens-bottleneck").click();
  await expect(page.getByTestId("xray-rank-finance")).not.toHaveAttribute("data-value", "na");
  await expect(page.getByTestId("xray-total-cost")).toHaveText("N/A");
  await page.getByTestId("xray-rank-finance").click();
  await expect(page.getByTestId("xray-detail-wait-cost")).toHaveText("N/A");
  const wait = page.locator('[data-testid="xray-wait"][data-kind="approval"]');
  await expect(wait).toContainText(/bước kiểm soát/);
  await expect(wait).toContainText("Kế toán trưởng");
  await page.waitForTimeout(1500);
  await shot(page, "8-live-bottleneck-na");
  // Cost: no department cost on the platform ⇒ every department N/A, the total is the summary's ($12.50).
  await page.getByTestId("xray-back").click();
  await page.getByTestId("xray-lens-cost").click();
  for (const g of ["finance", "hr"]) await expect(page.getByTestId(`xray-rank-${g}`)).toHaveAttribute("data-value", "na");
  await expect(page.getByTestId("xray-total")).toContainText("$12.50");
  await expect(page.getByTestId("xray-live-na")).toBeVisible();
  await expect(page.getByTestId("xray-assumed")).toHaveCount(0);
  await shot(page, "9-live-cost-na");
  for (const r of requests) { expect(r.method(), r.url()).toBe("GET"); expect(r.postData(), r.url()).toBeNull(); }
});

test("Live X-Ray, the runs read fails: every department N/A in every lens, nothing made up", async ({ page }) => {
  test.setTimeout(150_000);
  const requests = await liveXray(page, { "/v2/runs": 503, "/approvals": 503 });
  await expect.poll(() => page.evaluate(() => [...(window.__livingEnterpriseStore!.getState().liveFeed?.missing ?? [])]), { timeout: 20_000 }).toContain("runs");
  for (const lens of LENSES) {
    await page.getByTestId(`xray-lens-${lens}`).click();
    await expect(page.getByTestId("xray-overlay")).toHaveAttribute("data-xray-lens", lens);
    for (const g of ["finance", "hr"]) await expect(page.getByTestId(`xray-rank-${g}`)).toHaveAttribute("data-value", "na");
  }
  await page.getByTestId("xray-lens-wip").click();
  await expect(page.getByTestId("xray-live-na")).toBeVisible();
  await shot(page, "10-live-runs-failed");
  for (const r of requests) expect(r.method(), r.url()).toBe("GET");
});
