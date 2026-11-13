/**
 * Live Mode's Round 3 feed against a fake BFF (spec T-11, R-28): the real page, the real adapter, every
 * `/bff/api/*` request answered by `page.route`. Asserts that Live only ever sends GET, that runs and pending
 * approvals become the store's `liveFeed` (re-read every 30 s, SSE events applied in between), that the four
 * assumable fields and "waiting for data" are missing (N/A) by default, and that a failing endpoint marks only
 * its own field missing.
 */
import { expect, test, type Page, type Request, type Route } from "@playwright/test";
import { enter, switchToLiveMode } from "./helpers/shell";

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
  { run_id: "run-c", workflow_id: "wf_hr", status: "succeeded", started_at: iso(50 * MIN), finished_at: iso(20 * MIN) },
  { run_id: "run-d", workflow_id: null, status: "failed", started_at: iso(55 * MIN), finished_at: iso(30 * MIN) },
];
const APPROVALS = [{ approval_id: "ap-1", run_id: "run-b", step_id: "s1", approver_role: "Kế toán trưởng", status: "pending", created_at: iso(30 * MIN) }];
const SSE_BODY = `event: run.created\ndata: ${JSON.stringify({ event: "run.created", run_id: "run-sse", ts: iso(0), data: { workflow_id: "wf_hr" } })}\nid: 1\n\n`;

interface FakeBff { requests: Request[]; runsReads: () => number }

/**
 * Answers every BFF path the Live adapter reads. `fail` makes one path answer with an HTTP error every time;
 * `flaky` makes it answer 503 for its first N calls and normally after that; `expire` makes it answer 401 after its
 * first N calls (the session cookie ran out).
 */
async function fakeBff(page: Page, fail: Record<string, number> = {}, flaky: Record<string, number> = {}, expire: Record<string, number> = {}): Promise<FakeBff> {
  const requests: Request[] = [];
  const seen: Record<string, number> = {};
  let runsReads = 0;
  let streams = 0;
  page.on("request", (r) => { if (r.url().includes("/bff/")) requests.push(r); });
  await page.route("**/bff/api/**", async (route: Route) => {
    const url = new URL(route.request().url());
    const path = url.pathname.replace(/^\/bff\/api/, "");
    seen[path] = (seen[path] ?? 0) + 1;
    if (fail[path]) return route.fulfill({ status: fail[path], body: "" });
    if (seen[path] <= (flaky[path] ?? 0)) return route.fulfill({ status: 503, body: "" });
    if (expire[path] !== undefined && seen[path] > expire[path]) return route.fulfill({ status: 401, body: "" }); // the session cookie ran out
    const json = (body: unknown) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
    if (path === "/workers") return json({ items: ROSTER, next_cursor: null, has_more: false });
    if (path === "/metrics/value/summary") return json(SUMMARY);
    if (path === "/v2/runs") { runsReads++; return json({ items: RUNS, page: 1, page_size: 100, total: RUNS.length }); }
    if (path === "/approvals") return json(APPROVALS);
    if (path === "/runs/stream") {
      streams++;
      // First connection: one event, then the server closes; later reconnects are left hanging (an idle stream).
      if (streams === 1) return route.fulfill({ status: 200, headers: { "content-type": "text/event-stream" }, body: SSE_BODY });
      return;
    }
    return route.fulfill({ status: 404, body: "" });
  });
  return { requests, runsReads: () => runsReads };
}

/** The store's Live feed, serialisable (the Set as a sorted list). */
function liveFeed(page: Page) {
  return page.evaluate(() => {
    const f = window.__livingEnterpriseStore!.getState().liveFeed;
    return f ? { ...f, missing: [...f.missing].sort() } : null;
  });
}

const ALWAYS_MISSING = ["delayRates", "setupCost", "slaTargets", "teamCost", "waitData"];

test("Live feed: runs and pending approvals become the feed, GET only, re-read every 30 s, N/A where the platform has nothing", async ({ page }) => {
  test.setTimeout(150_000);
  const bff = await fakeBff(page);
  await enter(page, "/settings");
  await switchToLiveMode(page);
  await expect.poll(async () => (await liveFeed(page))?.items.length ?? 0, { timeout: 20_000 }).toBe(5);
  // The fake stream closes after its one event, so the adapter may be reconnecting; it never errors.
  expect(await page.evaluate(() => window.__livingEnterpriseStore!.getState().live.state)).not.toBe("error");

  const feed = (await liveFeed(page))!;
  expect(feed.mode).toBe("live");
  expect(feed.historyFrom).toBeNull(); // the whole (short) history was read
  const byId = Object.fromEntries(feed.items.map((i) => [i.id, i]));
  expect(byId["run-a"]).toMatchObject({ status: "running", groupId: "finance", workerIds: ["w-fin"] });
  expect(byId["run-b"]).toMatchObject({ status: "waiting_approval", groupId: "finance", waitingSince: NOW - 30 * MIN, approverRole: { vi: "Kế toán trưởng", en: "Kế toán trưởng" } });
  expect(byId["run-c"]).toMatchObject({ status: "done", groupId: "hr", finishedAt: NOW - 20 * MIN });
  expect(byId["run-d"]).toMatchObject({ status: "failed", groupId: null }); // workflow_id null ⇒ department not known
  expect(byId["run-sse"]).toMatchObject({ status: "running", groupId: "hr" }); // from the event stream, between two reads
  // The four numbers the platform does not have, and "waiting for data", are N/A until the table fills them.
  for (const f of ALWAYS_MISSING) expect(feed.missing).toContain(f);
  for (const f of ["runs", "approvals", "summary"]) expect(feed.missing).not.toContain(f);

  // Settings lists every endpoint Live reads.
  const status = page.getByTestId("live-status");
  for (const e of ["/bff/api/v2/runs", "/bff/api/approvals", "/bff/api/workers", "/bff/api/metrics/value/summary", "/bff/api/runs/stream"]) await expect(status).toContainText(e);

  // Re-read after 30 s (real clock).
  const before = bff.runsReads();
  await expect.poll(() => bff.runsReads(), { timeout: 45_000, intervals: [1_000] }).toBeGreaterThan(before);

  // Live never sends anything but GET, and never a body.
  expect(bff.requests.length).toBeGreaterThan(5);
  for (const r of bff.requests) {
    expect(r.method(), r.url()).toBe("GET");
    expect(r.postData(), r.url()).toBeNull();
  }
  const paths = new Set(bff.requests.map((r) => new URL(r.url()).pathname + new URL(r.url()).search));
  expect(paths).toContain("/bff/api/v2/runs?page=1&page_size=100");
  expect(paths).toContain("/bff/api/approvals?status=pending");
});

test("Live feed: a failing runs or approvals endpoint is N/A for that field only, nothing is made up", async ({ page }) => {
  const bff = await fakeBff(page, { "/v2/runs": 403, "/approvals": 500 });
  await enter(page, "/settings");
  await switchToLiveMode(page);
  await expect.poll(async () => (await liveFeed(page))?.missing ?? [], { timeout: 20_000 }).toContain("runs");
  const feed = (await liveFeed(page))!;
  expect(feed.missing).toContain("approvals");
  expect(feed.missing).not.toContain("summary");
  // Only what the stream itself reported, no run from the failed reads.
  expect(feed.items.map((i) => i.id).filter((id) => id !== "run-sse")).toEqual([]);
  expect(await page.evaluate(() => window.__livingEnterpriseStore!.getState().live.state)).not.toBe("error");
  for (const r of bff.requests) expect(r.method(), r.url()).toBe("GET");
});

test("Live feed: a user without the finance rights (403 on summary and event stream) still sees the office, runs and approvals, with cost N/A and a calm reason", async ({ page }) => {
  const crashes: string[] = [];
  page.on("pageerror", (e) => crashes.push(e.message));
  const bff = await fakeBff(page, { "/metrics/value/summary": 403, "/runs/stream": 403 });
  await enter(page, "/settings");
  await switchToLiveMode(page);
  await expect.poll(async () => (await liveFeed(page))?.items.length ?? 0, { timeout: 20_000 }).toBe(4);

  // The session is up (not "error"): roster, runs and approvals are all read.
  const state = await page.evaluate(() => {
    const s = window.__livingEnterpriseStore!.getState();
    return { live: s.live.state, workers: s.workers.map((w) => w.id).sort(), summary: s.liveSummary };
  });
  expect(state).toEqual({ live: "connected", workers: ["w-fin", "w-hr"], summary: null }); // no summary: nothing made up
  const feed = (await liveFeed(page))!;
  const byId = Object.fromEntries(feed.items.map((i) => [i.id, i]));
  expect(byId["run-b"]).toMatchObject({ status: "waiting_approval", waitingSince: NOW - 30 * MIN, approverRole: { vi: "Kế toán trưởng", en: "Kế toán trưởng" } });
  expect(byId["run-a"]).toMatchObject({ status: "running", groupId: "finance" });
  // Only the two refused sources are N/A (plus what the platform never has).
  expect(feed.missing).toEqual([...ALWAYS_MISSING, "stream", "summary"].sort());

  // The office is on screen, and cost reads N/A rather than 0 or a guess.
  await expect(page.getByTestId("app-shell")).toBeVisible();
  await expect(page.getByTestId("kpi-cost-value")).toHaveText("N/A");
  await expect(page.getByTestId("live-badge")).not.toContainText(/lỗi|error/i);

  // A visible, calm reason: the chip in the header, the full list in Settings.
  await expect(page.getByTestId("live-source-notice")).toContainText("(2)");
  await expect(page.getByTestId("live-source-summary")).toHaveText("Không có quyền xem chỉ số chi phí và giá trị");
  await expect(page.getByTestId("live-source-stream")).toHaveText("Không có quyền xem luồng sự kiện trực tiếp");
  await page.getByRole("button", { name: "en", exact: true }).click();
  await expect(page.getByTestId("live-source-summary")).toHaveText("No permission to view cost and value metrics");
  await page.getByRole("button", { name: "vi", exact: true }).click();

  // A refused source is asked once, not on every period; the others keep being read.
  const count = (p: string) => bff.requests.filter((r) => new URL(r.url()).pathname === `/bff/api${p}`).length;
  expect(count("/metrics/value/summary")).toBe(1);
  expect(count("/runs/stream")).toBe(1);
  for (const r of bff.requests) expect(r.method(), r.url()).toBe("GET");
  expect(crashes, crashes.join("\n")).toEqual([]);
});

test("Live feed: the summary being down (503) is N/A and retried with backoff until it reads", async ({ page }) => {
  const bff = await fakeBff(page, {}, { "/metrics/value/summary": 2 });
  await enter(page, "/settings");
  await switchToLiveMode(page);
  // While it is down: the office is up, cost is N/A, the reason says it could not be read.
  await expect(page.getByTestId("live-source-summary")).toHaveText("Chưa đọc được chỉ số chi phí và giá trị");
  await expect(page.getByTestId("kpi-cost-value")).toHaveText("N/A");
  await expect.poll(async () => (await liveFeed(page))?.items.length ?? 0, { timeout: 20_000 }).toBe(5);
  // Retried (about 0.5 s, then 1 s, jitter included): the figure arrives without a reload and the reason goes away.
  await expect.poll(() => page.evaluate(() => window.__livingEnterpriseStore!.getState().liveSummary?.costUsd ?? null), { timeout: 15_000 }).toBe(12.5);
  await expect(page.getByTestId("kpi-cost-value")).not.toHaveText("N/A");
  await expect(page.getByTestId("live-source-summary")).toHaveCount(0);
  expect((await liveFeed(page))!.missing).not.toContain("summary");
  const summaryCalls = bff.requests.filter((r) => new URL(r.url()).pathname === "/bff/api/metrics/value/summary").length;
  expect(summaryCalls).toBe(3);
});

test("Live feed: a 401 after the first reads (session expired) goes to the portal login, back to this page, not to an error screen", async ({ page }) => {
  test.setTimeout(120_000);
  const bff = await fakeBff(page, {}, {}, { "/v2/runs": 1 });
  // The portal login is another app: stand in for it so the redirect has somewhere to land.
  await page.route(/\/login(\?|$)/, (route) => route.fulfill({ status: 200, contentType: "text/html", body: "<!doctype html><title>login</title><p>login</p>" }));
  await enter(page, "/settings");
  await switchToLiveMode(page);
  // The first reads are fine: the office is up with its runs.
  await expect.poll(async () => (await liveFeed(page))?.items.length ?? 0, { timeout: 20_000 }).toBe(5);
  expect(await page.evaluate(() => window.__livingEnterpriseStore!.getState().live.state)).not.toBe("error");
  // The next 30 s read gets 401: same way out as at boot, returning to the page the user was on.
  await page.waitForURL(/\/login\?next=%2Fsettings$/, { timeout: 60_000 });
  const reads = bff.requests.filter((r) => new URL(r.url()).pathname === "/bff/api/v2/runs").length;
  expect(reads).toBe(2);
});

test("Demo Mode never goes to the login: nothing is read from the platform", async ({ page }) => {
  const bff = await fakeBff(page, {}, {}, { "/v2/runs": 0, "/workers": 0, "/approvals": 0 });
  await enter(page, "/settings");
  await expect(page.getByTestId("app-shell")).toBeVisible();
  await page.waitForTimeout(2_000);
  expect(new URL(page.url()).pathname).toBe("/settings");
  expect(bff.requests).toHaveLength(0);
});
