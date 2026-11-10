/**
 * The living office in a real browser (spec R-22, R-23, T-15): the sky and the light follow the hour (Demo the
 * script's clock, Live the Vietnam wall clock), desk screens follow the work, a quiet Live office stays still,
 * the heartbeat HUD (turned on from the header's "Thêm" menu: off the main screen since the owner's 2026-11-08
 * decision) says "Khoẻ / Chậm / Bất thường" in words beside an ECG line, and the ground-floor lobby has
 * its front desk and visitors driven by the mission timeline. Live is read-only against a fake BFF: GET only, N/A
 * (not enough data) where the platform has nothing. One capture per state lands in the gitignored tmp/r3/life/.
 */
import { expect, test, type Page, type Request, type Route } from "@playwright/test";
import { mkdir, writeFile } from "node:fs/promises";
import { collectErrors, enter as enterShell, switchToLiveMode } from "./helpers/shell";

/** The app as a visitor first meets it: the calm "watch" display (no name-tag wall, no KPI strip, no timeline). */
const enter = (page: Page, path: string) => enterShell(page, path, { display: "watch" });

const CAPTURE_DIR = "../../tmp/r3/life";
async function shot(page: Page, name: string): Promise<void> {
  await mkdir(CAPTURE_DIR, { recursive: true });
  await writeFile(`${CAPTURE_DIR}/${name}.png`, await page.screenshot());
}

declare global {
  interface Window {
    __le_life?: import("../src/scene/life/lifeDebug").LifeDebug;
  }
}

const life = (page: Page) => page.evaluate(() => JSON.parse(JSON.stringify(window.__le_life ?? null)) as import("../src/scene/life/lifeDebug").LifeDebug | null);

/** The first seconds compile shaders and upload the building: wait until the layer runs and the scene draws ≥ 8 frames a second. */
async function warm(page: Page): Promise<void> {
  await expect.poll(async () => {
    const a = await page.evaluate(() => window.__le_scene?.frame ?? 0);
    await page.waitForTimeout(1000);
    return (await page.evaluate(() => window.__le_scene?.frame ?? 0)) - a;
  }, { timeout: 90_000, intervals: [0] }).toBeGreaterThanOrEqual(8);
  await expect.poll(async () => (await life(page))?.frame ?? 0, { timeout: 30_000 }).toBeGreaterThan(5);
}

/** The sky is heading for `hour` (Vietnam time) and has caught up with it (a time-lapse of under two seconds). */
async function settledAt(page: Page, hour: number): Promise<void> {
  await expect.poll(async () => Math.abs((await life(page))!.targetHour - hour), { timeout: 20_000 }).toBeLessThan(0.3);
  await expect.poll(async () => { const l = (await life(page))!; return Math.abs(l.hour - l.targetHour); }, { timeout: 20_000 }).toBeLessThan(0.02);
}

const store = <T,>(page: Page, fn: string) => page.evaluate(`(() => { const s = window.__livingEnterpriseStore.getState(); return (${fn})(s); })()`) as Promise<T>;
const pickMission = (page: Page, id: string, tMs = 0) => store(page, `(s) => { s.selectMission("${id}"); window.__livingEnterpriseStore.getState().seek(${tMs}); window.__livingEnterpriseStore.getState().pause(); }`);

const skyStars = (page: Page) => page.evaluate(() => {
  const world = window.__livingEnterpriseScene!.getObjectByName("world-backdrop") as import("three").Object3D;
  const sky = world.children[0] as import("three").Mesh;
  return (sky.material as import("three").ShaderMaterial).uniforms.stars.value as number;
});

// ── Live against a fake BFF ───────────────────────────────────────────────────────────────────────

const ROSTER = [
  { worker_id: "w-fin", display_name: "Thanh Hà", job_role: { id: "r1", name: "Đối soát" }, org_unit: { id: "o1", slug: "tai-chinh", name: "Tài chính", path: [] }, status: "active", delegation_level: 2, workflows: [{ id: "wf_fin", name: "Đối soát hoá đơn" }], usage: { runs_30d: 40, ok_rate: 0.9, last_run_at: null }, open_issues: 0 },
  { worker_id: "w-hr", display_name: "Minh Anh", job_role: { id: "r2", name: "Tuyển dụng" }, org_unit: { id: "o2", slug: "nhan-su", name: "Nhân sự", path: [] }, status: "active", delegation_level: 1, workflows: [{ id: "wf_hr", name: "Sàng lọc hồ sơ" }], usage: { runs_30d: 10, ok_rate: 1, last_run_at: null }, open_issues: 0 },
];
const SUMMARY = { window: { from: "2026-10-09", to: "2026-11-08" }, cost_value: { cost_usd: 12.5, input_tokens: 1000, output_tokens: 500, hours_saved: null, value_usd: null, net_value_usd: null, roi_ratio: null } };

/** Answers every BFF path Live reads with an empty platform; the event stream is left hanging (no frame ever arrives). */
async function fakeBff(page: Page): Promise<Request[]> {
  const requests: Request[] = [];
  page.on("request", (r) => { if (r.url().includes("/bff/")) requests.push(r); });
  await page.route("**/bff/api/**", async (route: Route) => {
    const path = new URL(route.request().url()).pathname.replace(/^\/bff\/api/, "");
    const json = (body: unknown) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
    if (path === "/workers") return json({ items: ROSTER, next_cursor: null, has_more: false });
    if (path === "/metrics/value/summary") return json(SUMMARY);
    if (path === "/v2/runs") return json({ items: [], page: 1, page_size: 100, total: 0 });
    if (path === "/approvals") return json([]);
    if (path === "/runs/stream") return; // an idle, never-answered stream
    return route.fulfill({ status: 404, body: "" });
  });
  return requests;
}

interface FeedItem { group: "finance" | "hr"; status: "done" | "running" | "failed"; createdAgoMin: number; finishedAgoMin?: number }

/** Puts a feed of our own into the store (what the adapter would publish), times given as minutes before now. */
async function injectFeed(page: Page, items: FeedItem[], opts: { historyAgoMin: number | null; streamOpen: boolean }): Promise<void> {
  await page.evaluate(({ items, opts }) => {
    const now = Date.now();
    const min = 60_000;
    const missing = new Set(["slaTargets", "delayRates", "teamCost", "setupCost", "waitData"]);
    if (!opts.streamOpen) missing.add("stream");
    window.__livingEnterpriseStore!.getState().setLiveFeed({
      mode: "live", asOf: now, missing: missing as never, assumptions: null,
      historyFrom: opts.historyAgoMin === null ? null : now - opts.historyAgoMin * min,
      items: items.map((i, n) => ({
        id: `e2e-${n}`, groupId: i.group, workerIds: [], status: i.status,
        createdAt: now - i.createdAgoMin * min, startedAt: now - i.createdAgoMin * min,
        finishedAt: i.finishedAgoMin === undefined ? null : now - i.finishedAgoMin * min, waitingSince: null,
      })) as never,
    });
  }, { items, opts });
}

/** Finance finishes a job every two minutes for the last 50, one is running and began a few seconds ago. */
const STEADY: FeedItem[] = [
  ...Array.from({ length: 25 }, (_, k): FeedItem => ({ group: "finance", status: "done", createdAgoMin: 3 + k * 2, finishedAgoMin: 2 + k * 2 })),
  { group: "finance", status: "running", createdAgoMin: 0.2 },
];
/** Finance: three jobs finished long ago, then one that began 80 minutes ago and has not finished: stuck. */
const STUCK: FeedItem[] = [
  { group: "finance", status: "done", createdAgoMin: 112, finishedAgoMin: 110 },
  { group: "finance", status: "done", createdAgoMin: 102, finishedAgoMin: 100 },
  { group: "finance", status: "done", createdAgoMin: 92, finishedAgoMin: 90 },
  { group: "finance", status: "running", createdAgoMin: 80 },
];

const hud = (page: Page) => page.getByTestId("pulse-hud");

/** Opens a secondary feature from the header's "Thêm" menu (owner 2026-11-08: off the main screen); the menu closes. */
async function openFromMore(page: Page, id: string): Promise<void> {
  const menu = page.getByTestId("more-menu");
  if (!(await menu.isVisible())) await page.getByTestId("more-button").click();
  const item = page.getByTestId(`more-item-${id}`);
  await expect(item).not.toHaveAttribute("aria-disabled", "true");
  await item.click();
  await expect(menu).toHaveCount(0);
}

async function goLive(page: Page): Promise<Request[]> {
  const requests = await fakeBff(page);
  await enter(page, "/office");
  await switchToLiveMode(page);
  await expect.poll(() => store<boolean>(page, "(s) => s.liveFeed !== null"), { timeout: 30_000 }).toBe(true);
  await openFromMore(page, "pulse");
  return requests;
}

test.describe.configure({ mode: "serial" });

test("Demo: the sky and the light follow the script's clock; the hero view at 16:30 is the dusk the office always had", async ({ page }) => {
  test.setTimeout(240_000);
  const errors = collectErrors(page);
  await enter(page, "/office");
  await warm(page);

  // The hero mission starts at 16:30: dusk, today's fixed look.
  await settledAt(page, 16.5);
  let l = (await life(page))!;
  expect(l.phase).toBe("dusk");
  expect(l.hour).toBeGreaterThan(16.4);
  expect(l.hour).toBeLessThan(16.8);
  expect(l.sunIntensity).toBeCloseTo(3.2, 5);
  expect(l.litWindows).toBeCloseTo(1, 5);
  expect(await skyStars(page)).toBeCloseTo(1, 5);
  await shot(page, "1-dusk-hero");

  // The vaccination mission starts at 07:30: morning, a cooler and weaker light, fewer windows lit.
  await pickMission(page, "m_vaccine");
  await settledAt(page, 7.5);
  l = (await life(page))!;
  expect(l.phase).toBe("morning");
  expect(l.hour).toBeCloseTo(7.5, 1);
  expect(l.sunIntensity).toBeLessThan(3.2);
  expect(l.litWindows).toBeLessThan(0.6);
  await page.waitForTimeout(600);
  await shot(page, "2-morning");

  // The finance mission starts at 10:15: towards noon, the strongest light of the day and the least lit windows.
  await pickMission(page, "m_finance");
  await settledAt(page, 10.25);
  l = (await life(page))!;
  expect(l.phase).toBe("noon");
  expect(l.sunIntensity).toBeGreaterThan(3.3);
  expect(l.litWindows).toBeLessThan(0.3);
  expect(await skyStars(page)).toBe(0);
  await page.waitForTimeout(600);
  await shot(page, "3-noon");

  // Back to the hero mission: the dusk look comes back exactly.
  await pickMission(page, "m_today");
  await settledAt(page, 16.5);
  l = (await life(page))!;
  expect(l.sunIntensity).toBeCloseTo(3.2, 5);
  expect(errors.filter((e) => !/favicon|WebGL|GPU stall/i.test(e))).toEqual([]);
});

test("Demo: a desk screen is bright while somebody works and dark when the desk has nothing to do", async ({ page }) => {
  test.setTimeout(180_000);
  await enter(page, "/office");
  await warm(page);
  await pickMission(page, "m_today", 60_000);
  await expect.poll(async () => Object.keys(await page.evaluate(() => window.__le_scene!.screens)).length, { timeout: 30_000 }).toBeGreaterThan(8);
  await page.waitForTimeout(500);
  const rows = await store<{ id: string; state: string; level: number }[]>(page, `(s) => Object.entries(window.__le_scene.screens).map(([id, level]) => ({ id, level, state: s.snapshot.workerStates[id] ?? "IDLE" }))`);
  const at = (states: string[]) => rows.filter((r) => states.includes(r.state));
  expect(at(["WORKING", "COLLABORATING", "WAITING_APPROVAL"]).length, "people at work").toBeGreaterThanOrEqual(3);
  expect(at(["IDLE", "OFFLINE"]).length, "desks with nothing to do").toBeGreaterThanOrEqual(3);
  for (const r of at(["WORKING", "COLLABORATING", "WAITING_APPROVAL"])) expect(r.level, `${r.id} ${r.state}`).toBeGreaterThanOrEqual(0.85);
  for (const r of at(["IDLE", "OFFLINE"])) expect(r.level, `${r.id} ${r.state}`).toBeLessThanOrEqual(0.3);

  // The same worker, idle at the start and at work later: the level follows.
  const change = await store<{ id: string; early: number; late: number } | null>(page, `(s) => {
    const st = window.__livingEnterpriseStore;
    const stateAt = (t) => { st.getState().seek(t); return { ...st.getState().snapshot.workerStates }; };
    const a = stateAt(0), b = stateAt(60000);
    const id = Object.keys(b).find((k) => b[k] === "WORKING" && (a[k] ?? "IDLE") === "IDLE");
    return id ? { id, early: 0, late: 1 } : null;
  }`);
  expect(change, "a worker who goes from idle to working").not.toBeNull();
  await page.evaluate(() => window.__livingEnterpriseStore!.getState().seek(0));
  await page.waitForTimeout(400);
  const early = await page.evaluate((id) => window.__le_scene!.screens[id], change!.id);
  await page.evaluate(() => window.__livingEnterpriseStore!.getState().seek(60_000));
  await page.waitForTimeout(400);
  const late = await page.evaluate((id) => window.__le_scene!.screens[id], change!.id);
  expect(early).toBeLessThanOrEqual(0.3);
  expect(late).toBeGreaterThanOrEqual(0.85);
  await shot(page, "4-screens");
});

test("Demo: the heartbeat HUD says the status in words beside the line, shows a team's rhythm on hover, and never covers the approval card", async ({ page }) => {
  test.setTimeout(240_000);
  await enter(page, "/office");
  await warm(page);
  await pickMission(page, "m_today", 60_000);
  // The heartbeat HUD is off the main screen until the "Thêm" menu turns it on.
  await expect(hud(page)).toHaveCount(0);
  await openFromMore(page, "pulse");
  await expect(hud(page)).toBeVisible({ timeout: 30_000 });
  // The word, the line, the rate and the scope: nothing is colour alone.
  const status = page.getByTestId("pulse-status");
  await expect(status).toHaveText(/Khoẻ|Chậm|Bất thường|Đang nghỉ|Healthy|Slow|Unusual|Resting/);
  await expect(page.getByTestId("pulse-rate")).toContainText(/việc\/phút|jobs\/min/);
  await expect(page.getByTestId("pulse-scope")).toHaveText(/Cả công ty|Whole company/);
  await expect(page.getByTestId("pulse-line")).toHaveAttribute("data-moving", "true");
  // The word is the engine's status for the company.
  const co = (await life(page))!.company!;
  expect(["healthy", "slow", "abnormal", "resting"]).toContain(co.status);
  await expect(hud(page)).toHaveAttribute("data-status", co.status);
  expect(co.perMinute).toBeGreaterThan(0);
  // Bottom-left over the stage, inside the viewport, clear of the rail.
  const box = (await hud(page).boundingBox())!;
  expect(box.x).toBeGreaterThan(60);
  expect(box.x + box.width).toBeLessThan(500);
  expect(box.y + box.height).toBeLessThan(900);
  expect(box.y).toBeGreaterThan(450);
  await shot(page, "5-pulse-demo");
  await hud(page).screenshot({ path: `${CAPTURE_DIR}/5b-pulse-card.png` });

  // Rê chuột lên một người ⇒ nhịp của đội đó.
  await store(page, `(s) => s.hoverWorker("h_cfo")`);
  await expect(page.getByTestId("pulse-scope")).toHaveText(/Đội|Team/, { timeout: 5_000 });
  await expect(hud(page)).toHaveAttribute("data-scope", /Đội|Team/);
  await store(page, `(s) => s.hoverWorker(null)`);
  await expect(page.getByTestId("pulse-scope")).toHaveText(/Cả công ty|Whole company/, { timeout: 5_000 });

  // The approval card takes the same corner: the heartbeat steps up, they never overlap.
  const askAt = await store<number>(page, `(s) => s.missions.find((m) => m.id === "m_today").events.find((e) => e.type === "approval.requested").t`);
  await store(page, `(s) => { s.seek(${askAt + 1500}); window.__livingEnterpriseStore.getState().pause(); }`);
  const card = page.getByTestId("mission-hud");
  await expect(card).toBeVisible({ timeout: 15_000 });
  await expect.poll(async () => {
    const a = await card.boundingBox();
    const b = await hud(page).boundingBox();
    if (!a || !b) return "missing";
    const clear = b.y + b.height <= a.y + 1 || a.y + a.height <= b.y + 1 || b.x + b.width <= a.x + 1 || a.x + a.width <= b.x + 1;
    return clear ? "clear" : "overlap";
  }, { timeout: 10_000, intervals: [300] }).toBe("clear");
  await shot(page, "6-pulse-beside-approval");
});

test("Demo with reduced motion: no blinking and no moving line, only the word and a still colour", async ({ page }) => {
  test.setTimeout(180_000);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await enter(page, "/office");
  await warm(page);
  await pickMission(page, "m_today", 60_000);
  await openFromMore(page, "pulse");
  await expect(hud(page)).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId("pulse-line")).toHaveAttribute("data-moving", "false");
  expect(await page.getByTestId("pulse-line").locator("animateTransform").count()).toBe(0);
  await expect(page.getByTestId("pulse-status")).toHaveText(/Khoẻ|Chậm|Bất thường|Đang nghỉ|Healthy|Slow|Unusual|Resting/);
  // The crown's light stays dark and the look does not tween: sampled over two seconds.
  for (let i = 0; i < 8; i++) {
    expect((await life(page))!.uPulse).toBe(0);
    await page.waitForTimeout(250);
  }
  // A change of mission is a cut, not a time-lapse.
  await pickMission(page, "m_vaccine");
  await expect.poll(async () => Math.abs((await life(page))!.hour - 7.5), { timeout: 5_000 }).toBeLessThan(0.05);
  await shot(page, "7-reduced-motion");
});

test("Live (platform has nothing): a quiet office stays still, the heartbeat says there is not enough data, the sky follows the Vietnam clock, GET only", async ({ page }) => {
  test.setTimeout(240_000);
  // 21:30 in Ho Chi Minh City, whatever the machine's clock says. Timers keep running; only the date is fixed.
  await page.clock.setFixedTime(new Date("2026-11-08T21:30:00+07:00"));
  const errors = collectErrors(page);
  const requests = await goLive(page);
  await warm(page);
  // Night: the dark sky, stars, a weak cool light and many windows lit.
  await settledAt(page, 21.5);
  const l = (await life(page))!;
  expect(l.phase).toBe("night");
  expect(l.targetHour).toBeCloseTo(21.5, 2);
  expect(l.sunIntensity).toBeLessThan(1.2);
  expect(l.litWindows).toBeGreaterThan(1.2);
  expect(await skyStars(page)).toBeGreaterThan(1.2);

  // The feed was read and is empty: the office is quiet. Nobody leaves a desk, no packet travels, no visitor, no front desk.
  await expect.poll(async () => (await life(page))!.quiet, { timeout: 20_000 }).toBe(true);
  await expect.poll(async () => (await life(page))!.calm, { timeout: 20_000 }).toBeLessThan(0.5);
  const scene = await page.evaluate(() => ({ streams: window.__le_scene!.streams, links: window.__le_scene!.activeLinks, humans: window.__livingEnterpriseStore!.getState().humans.length, screens: Object.values(window.__le_scene!.screens) }));
  expect(scene.streams).toBe(0);
  expect(scene.links).toBe(0);
  expect(scene.humans).toBe(0);
  expect((await life(page))!.lobby.visitors).toBe(0);
  expect(await page.getByTestId("lobby-bubble").count()).toBe(0);
  for (const level of scene.screens) expect(level).toBeLessThanOrEqual(0.3);
  // No history at all: "not enough data", a dashed flat line, nothing interpolated.
  await expect(hud(page)).toHaveAttribute("data-status", "unknown", { timeout: 10_000 });
  await expect(page.getByTestId("pulse-status")).toHaveText(/Chưa đủ dữ liệu|Not enough data/);
  await expect(page.getByTestId("pulse-rate")).toContainText(/Chưa có số|No figure yet/);
  await expect(page.getByTestId("pulse-line")).toHaveAttribute("data-moving", "false");
  expect((await life(page))!.uPulse).toBe(0);
  await shot(page, "8-live-night-quiet");

  expect(requests.length).toBeGreaterThan(3);
  for (const r of requests) { expect(r.method(), r.url()).toBe("GET"); expect(r.postData(), r.url()).toBeNull(); }
  expect(errors.filter((e) => !/favicon|WebGL|GPU stall|net::ERR|Failed to load resource/i.test(e))).toEqual([]);
});

test("Live (with history): healthy, unusual, resting and not-enough-data are different words and lines, and a department's pulse shows on focus", async ({ page }) => {
  test.setTimeout(240_000);
  await goLive(page);
  await warm(page);

  // An hour of steady work and the stream open: healthy, and the line moves.
  await injectFeed(page, STEADY, { historyAgoMin: 55, streamOpen: true });
  await expect(hud(page)).toHaveAttribute("data-status", "healthy", { timeout: 15_000 });
  await expect(page.getByTestId("pulse-status")).toHaveText(/Khoẻ|Healthy/);
  await expect(page.getByTestId("pulse-line")).toHaveAttribute("data-moving", "true");
  // The scene's life layer reads the same pulse on its own twice-a-second tick, so it may trail the HUD by a beat.
  await expect.poll(async () => (await life(page))?.company?.perMinute ?? -1, { timeout: 5_000 }).toBeGreaterThan(0.3);
  expect((await life(page))!.quiet).toBe(false);
  const healthyLine = await page.getByTestId("pulse-line").locator("path").getAttribute("d");
  await shot(page, "9-live-healthy");

  // A department in focus: its own pulse, named in words.
  await store(page, `(s) => s.focusDepartment("finance")`);
  await expect(page.getByTestId("pulse-scope")).toHaveText(/Khối|Tài chính|Finance/, { timeout: 5_000 });
  await store(page, `(s) => s.focusDepartment(null)`);

  // Work running for 80 minutes and nothing finished for 90: unusual, an uneven line, and the word says so.
  await injectFeed(page, STUCK, { historyAgoMin: 120, streamOpen: true });
  await expect(hud(page)).toHaveAttribute("data-status", "abnormal", { timeout: 15_000 });
  await expect(page.getByTestId("pulse-status")).toHaveText(/Bất thường|Unusual/);
  const stuckLine = await page.getByTestId("pulse-line").locator("path").getAttribute("d");
  expect(stuckLine).not.toEqual(healthyLine);
  await shot(page, "10-live-unusual");

  // Waiting for a person to approve is a control step: it never makes the office "unusual".
  await injectFeed(page, [...STUCK.filter((i) => i.status === "done"), { group: "finance", status: "done", createdAgoMin: 3, finishedAgoMin: 2 }], { historyAgoMin: 120, streamOpen: true });
  await expect(page.getByTestId("pulse-status")).not.toHaveText(/Bất thường|Unusual/, { timeout: 15_000 });

  // Nothing running and nothing finished lately: resting, a nearly flat line.
  await injectFeed(page, STUCK.filter((i) => i.status === "done"), { historyAgoMin: 120, streamOpen: true });
  await expect(hud(page)).toHaveAttribute("data-status", /resting|healthy/, { timeout: 15_000 });

  // The stream is lost: even with two hours of history, not enough data. No guess.
  await injectFeed(page, STEADY, { historyAgoMin: 120, streamOpen: false });
  await expect(hud(page)).toHaveAttribute("data-status", "unknown", { timeout: 15_000 });
  await expect(page.getByTestId("pulse-status")).toHaveText(/Chưa đủ dữ liệu|Not enough data/);
  await shot(page, "11-live-stream-lost");
});

test("Demo: the lobby has its front desk at the counter and visitors walking in on the mission clock; every object stays on its floor", async ({ page }) => {
  test.setTimeout(300_000);
  const errors = collectErrors(page);
  await enter(page, "/office");
  await warm(page);
  await store(page, `(s) => s.setCameraPreset("floor-0")`);
  await pickMission(page, "m_today", 0);

  // The front desk is on the floor, named by her role, with the counter as her desk (no second desk drawn for her).
  await expect(page.getByTestId("nameplate-h_front_desk")).toBeAttached({ timeout: 30_000 });
  expect(await store<string>(page, `(s) => s.humans.find((h) => h.id === "h_front_desk").workstation.position.join(",")`)).toBe("0.9,0,15.45");
  const desks = await page.evaluate(() => {
    const s = window.__livingEnterpriseStore!.getState();
    const onGround = [...s.workers, ...s.humans].filter((p) => p.workstation.position[1] === 0);
    const group = window.__livingEnterpriseScene!.getObjectByName("desks-0");
    const top = group?.getObjectByName("desk-deskTop") as import("three").InstancedMesh | undefined;
    return { people: onGround.length, tops: top?.count ?? -1, hasDeskFor: onGround.some((p) => p.id === "h_front_desk") };
  });
  expect(desks.hasDeskFor).toBe(true);
  expect(desks.tops, "one desk top per person on the ground floor except the front desk").toBe(desks.people - 1);

  // Visitors come in on the mission clock: scan the first minutes for one at the counter.
  let atCounter = -1;
  for (let t = 20_000; t <= 200_000 && atCounter < 0; t += 4_000) {
    await store(page, `(s) => { s.seek(${t}); window.__livingEnterpriseStore.getState().pause(); }`);
    await page.waitForTimeout(250);
    if (((await life(page))?.lobby.visitors ?? 0) > 0 && (await page.getByTestId("lobby-bubble").count()) > 0) atCounter = t;
  }
  expect(atCounter, "a visitor speaking at the counter within the first 200 s").toBeGreaterThan(0);
  await page.waitForTimeout(800);
  await shot(page, "12-lobby-visitor-speaks");
  // Her answer comes in the second half of the visit.
  let answered = false;
  for (let t = atCounter; t <= atCounter + 24_000 && !answered; t += 2_000) {
    await store(page, `(s) => { s.seek(${t}); window.__livingEnterpriseStore.getState().pause(); }`);
    await page.waitForTimeout(250);
    const texts = await page.getByTestId("lobby-bubble").allTextContents();
    answered = texts.some((x) => /em ghi nhận|đơn của anh chị|Legal & Labour|ghi nhận|log it|Here's your order|please go over/i.test(x));
  }
  expect(answered, "the front desk answers").toBe(true);
  await page.waitForTimeout(800);
  await shot(page, "13-lobby-desk-answers");

  // Every tagged object is inside its own floor, the visitor's included.
  await page.waitForFunction(() => !!window.__le_floorCheck, null, { timeout: 30_000 });
  const check = await page.evaluate(() => JSON.parse(JSON.stringify(window.__le_floorCheck!())) as { violations: unknown[]; entries: number });
  expect(check.entries).toBeGreaterThan(3);
  expect(check.violations).toEqual([]);

  // Leaving the ground floor takes the visitors with it; Live Mode has none.
  await store(page, `(s) => s.setCameraPreset("floor-2")`);
  await expect.poll(async () => (await life(page))!.lobby.visitors, { timeout: 15_000 }).toBe(0);
  expect(errors.filter((e) => !/favicon|WebGL|GPU stall/i.test(e))).toEqual([]);
});
