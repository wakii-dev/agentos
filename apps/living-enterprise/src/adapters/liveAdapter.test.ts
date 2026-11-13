import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderHook } from "@testing-library/react";
import { useStore } from "@/engine/store";
import { DEMO_WORKERS } from "@/demo/workers";
import { createDemoAdapter } from "./demoAdapter";
import { LIVE_STATE_HOLD_MS, WORKERS_MAX_PAGES, errorCode, startLiveSession, useLiveAdapter } from "./liveAdapter";
import { LIVE_REFRESH_MS } from "./liveFeed";
import { useLiveSources } from "./liveSources";
import { redirectToLogin } from "./session";
import type { PortalWorker } from "./liveMapping";

// The default 401 handler is the real browser redirect; keep it out of jsdom. Tests that exercise the real
// function pass it through `onUnauthorized` with a stub location.
vi.mock("./session", async (importOriginal) => ({ ...(await importOriginal<typeof import("./session")>()), redirectToLogin: vi.fn() }));

const enc = new TextEncoder();
const initial = useStore.getState();
const macrotask = () => new Promise<void>((r) => setImmediate(r));
/** Several macrotasks so fetch → json → stream reads all settle (no faked timers involved). */
async function settle(n = 6): Promise<void> { for (let i = 0; i < n; i++) await macrotask(); }

const roster: PortalWorker[] = [
  { worker_id: "A", display_name: "An", job_role: { id: "r", name: "Phân tích tài chính" }, org_unit: { id: "o", slug: "fin", name: "Tài chính", path: [] }, status: "active", delegation_level: 2, workflows: [{ id: "wf_1", name: "Đối soát" }], usage: { runs_30d: 10, ok_rate: 1, last_run_at: null }, open_issues: 0 },
  { worker_id: "B", display_name: "Bình", job_role: null, org_unit: null, status: "archived", delegation_level: 1, workflows: [{ id: "wf_1", name: "Đối soát" }], usage: null, open_issues: 0 },
];
const summary = { tenant_id: "t", window: { from: "2026-10-07", to: "2026-11-06" }, cost_value: { cost_usd: 3.5, input_tokens: 10, output_tokens: 5, hours_saved: null, value_usd: 100, net_value_usd: 96.5, roi_ratio: null } };

interface Stream { push(frame: string): void; close(): void }

const RUNS_PATH = "/bff/api/v2/runs?page=1&page_size=100";
const APPROVALS_URL = "/bff/api/approvals?status=pending";
const runsBody = { items: [{ run_id: "r0", workflow_id: "wf_1", status: "awaiting_approval", started_at: "2026-11-06T08:00:00+07:00", finished_at: null }], page: 1, page_size: 100, total: 1 };
const approvalsBody = [{ approval_id: "ap1", run_id: "r0", step_id: "s1", approver_role: "Kế toán trưởng", status: "pending", created_at: "2026-11-06T08:30:00+07:00" }];

/** A status, or "network" (fetch rejects), for one call. `n` counts the calls to that path (1 = first). */
type Fail = number | "network" | undefined;
interface FetchOpts {
  workersStatus?: number; summaryStatus?: number; runsStatus?: number; approvalsStatus?: number; streamStatus?: number;
  /** Per call: fail this one (overrides the fixed statuses above). */
  failWhen?: (path: string, n: number) => Fail;
  /** Roster pages by cursor ("" = first). Default: the whole roster in one page. */
  workersPages?: (cursor: string) => { items: PortalWorker[]; next_cursor: string | null; has_more: boolean };
}

function makeFetch(opts: FetchOpts = {}) {
  const streams: Stream[] = [];
  const calls: { url: string; init?: RequestInit }[] = [];
  const counts = new Map<string, number>();
  const json = (st: number | undefined, body: unknown) => new Response((st ?? 200) === 200 ? JSON.stringify(body) : null, { status: st ?? 200, statusText: "x" });
  const fetchImpl = vi.fn(async (url: string, init?: RequestInit): Promise<Response> => {
    calls.push({ url, init });
    const path = new URL(url, "http://x").pathname.replace(/^\/bff\/api/, "");
    const n = (counts.get(path) ?? 0) + 1;
    counts.set(path, n);
    const f = opts.failWhen?.(path, n);
    if (f === "network") throw new TypeError("Failed to fetch");
    const fixed = path === "/workers" ? opts.workersStatus : path === "/metrics/value/summary" ? opts.summaryStatus : path === "/v2/runs" ? opts.runsStatus : path === "/approvals" ? opts.approvalsStatus : opts.streamStatus;
    const status = f ?? fixed;
    if (status !== undefined && status !== 200) return json(status, null);
    if (url.startsWith("/bff/api/workers?")) {
      const cursor = new URL(url, "http://x").searchParams.get("cursor") ?? "";
      return json(undefined, opts.workersPages ? opts.workersPages(cursor) : { items: roster, next_cursor: null, has_more: false });
    }
    if (url.endsWith("/metrics/value/summary")) return json(undefined, summary);
    if (url === RUNS_PATH) return json(undefined, runsBody);
    if (url === APPROVALS_URL) return json(undefined, approvalsBody);
    if (url.endsWith("/runs/stream")) {
      let ctrl!: ReadableStreamDefaultController<Uint8Array>;
      const body = new ReadableStream<Uint8Array>({ start(c) { ctrl = c; } });
      init?.signal?.addEventListener("abort", () => { try { ctrl.error(Object.assign(new Error("aborted"), { name: "AbortError" })); } catch { /* closed */ } });
      streams.push({ push: (f) => ctrl.enqueue(enc.encode(f)), close: () => ctrl.close() });
      return new Response(body, { status: 200 });
    }
    throw new Error(`unexpected url ${url}`);
  });
  return { fetchImpl, streams, calls };
}

const frame = (event: string, env: Record<string, unknown>, id: number) => `event: ${event}\ndata: ${JSON.stringify({ event, ts: "2026-11-06T02:00:00.000Z", ...env })}\nid: ${id}\n\n`;

beforeEach(() => { useStore.setState(initial, true); useLiveSources.getState().reset(); });
afterEach(() => { vi.useRealTimers(); useStore.setState(initial, true); useLiveSources.getState().reset(); });

describe("errorCode", () => {
  it("maps auth statuses to short codes the UI can translate", () => {
    expect(errorCode(401)).toBe("unauthorized");
    expect(errorCode(403)).toBe("forbidden");
    expect(errorCode(404)).toBe("not_found");
    expect(errorCode(503)).toBe("http_503");
  });
});

describe("startLiveSession", () => {
  it("loads the roster + summary read-only, then follows run events to worker states", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const { fetchImpl, streams, calls } = makeFetch();
    const dispose = startLiveSession({ fetchImpl, now: () => 1_000, jitter: () => 0 });
    expect(useStore.getState().live.state).toBe("connecting");
    await settle();
    const s1 = useStore.getState();
    expect(s1.live).toEqual({ state: "connected", lastEventAt: 1_000 });
    expect(s1.workers.map((w) => w.id)).toEqual(["A", "B"]);
    expect(s1.workers[0].stats.provenance).toBe("measured");
    expect(s1.liveStates).toEqual({ A: "IDLE", B: "OFFLINE" });
    expect(s1.liveSummary).toEqual({ window: summary.window, costUsd: 3.5, inputTokens: 10, outputTokens: 5, hoursSaved: null, valueUsd: 100, netValueUsd: 96.5, roiRatio: null });
    expect(calls.map((c) => c.url)).toEqual(["/bff/api/workers?limit=50", "/bff/api/metrics/value/summary", RUNS_PATH, APPROVALS_URL, "/bff/api/runs/stream"]);
    for (const c of calls) {
      expect(c.init?.method ?? "GET").toBe("GET");
      expect(c.init?.body).toBeUndefined();
      expect(c.init?.credentials).toBe("include");
      expect((c.init?.headers as Record<string, string>)["Accept-Language"]).toBe("vi");
    }
    expect(streams).toHaveLength(1);
    // The Round 3 feed: the run waits for its approval since the approval was created; the stream is open.
    const feed = s1.liveFeed!;
    expect(feed).toMatchObject({ mode: "live", asOf: 1_000, historyFrom: null, assumptions: null });
    // wf_1 is shared by A (Tài chính → finance) and B (no org unit → executive): department not known, never a guess.
    expect(feed.items).toEqual([{
      id: "r0", groupId: null, workerIds: ["A", "B"], status: "waiting_approval", createdAt: Date.parse("2026-11-06T08:00:00+07:00"),
      startedAt: Date.parse("2026-11-06T08:00:00+07:00"), finishedAt: null, waitingSince: Date.parse("2026-11-06T08:30:00+07:00"),
      approverRole: { vi: "Kế toán trưởng", en: "Kế toán trưởng" }, workflowId: "wf_1",
    }]);
    expect([...feed.missing].sort()).toEqual(["delayRates", "setupCost", "slaTargets", "teamCost", "waitData"]);

    streams[0].push(frame("run.created", { run_id: "r1", data: { workflow_id: "wf_1" } }, 1));
    await settle();
    expect(useStore.getState().liveStates).toEqual({ A: "WORKING", B: "OFFLINE" }); // B is offline → never animates
    expect(useStore.getState().liveFeed!.items.map((i) => [i.id, i.status])).toEqual([["r1", "running"], ["r0", "waiting_approval"]]);
    streams[0].push(frame("run.succeeded", { run_id: "r1", data: {} }, 2));
    await settle();
    expect(useStore.getState().liveStates.A).toBe("COMPLETED");
    expect(useStore.getState().liveFeed!.items[0]).toMatchObject({ id: "r1", status: "done", finishedAt: Date.parse("2026-11-06T02:00:00.000Z") });
    vi.advanceTimersByTime(LIVE_STATE_HOLD_MS + 1); // also the 30 s feed refresh: runs + approvals read again
    await settle();
    expect(useStore.getState().liveStates.A).toBe("IDLE");
    expect(calls.slice(5).map((c) => c.url)).toEqual([RUNS_PATH, APPROVALS_URL]);
    streams[0].push(frame("kb.something", { run_id: "zzz" }, 3)); // unknown → ignored, still a heartbeat
    await settle();
    expect(useStore.getState().liveStates.A).toBe("IDLE");
    expect(useStore.getState().live.state).toBe("connected");
    expect(fetchImpl).toHaveBeenCalledTimes(7);
    expect(calls.every((c) => (c.init?.method ?? "GET") === "GET")).toBe(true);
    dispose();
  });

  it("a failing runs or approvals read only marks that field missing: the session stays connected", async () => {
    const { fetchImpl } = makeFetch({ runsStatus: 403, approvalsStatus: 500 });
    const dispose = startLiveSession({ fetchImpl, now: () => 7, jitter: () => 0 });
    await settle();
    const s = useStore.getState();
    expect(s.live.state).toBe("connected");
    expect(s.liveFeed!.items).toEqual([]);
    expect(s.liveFeed!.missing.has("runs")).toBe(true);
    expect(s.liveFeed!.missing.has("approvals")).toBe(true);
    expect(s.liveFeed!.missing.has("summary")).toBe(false);
    dispose();
  });

  it("the stream dropping marks it missing in the feed until it is back", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const { fetchImpl, streams } = makeFetch();
    const dispose = startLiveSession({ fetchImpl, now: () => 9, jitter: () => 0 });
    await settle();
    expect(useStore.getState().liveFeed!.missing.has("stream")).toBe(false);
    streams[0].close();
    await settle();
    expect(useStore.getState().liveFeed!.missing.has("stream")).toBe(true);
    vi.advanceTimersByTime(1_000); // backoff, then a new stream
    await settle();
    expect(streams).toHaveLength(2);
    expect(useStore.getState().liveFeed!.missing.has("stream")).toBe(false);
    dispose();
  });

  it("401 on the roster ⇒ the login redirect, no error screen and no simulated fallback", async () => {
    const { fetchImpl } = makeFetch({ workersStatus: 401 });
    const onUnauthorized = vi.fn();
    const dispose = startLiveSession({ fetchImpl, onUnauthorized });
    await settle();
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
    expect(useStore.getState().live.state).not.toBe("error"); // the login redirect, not an error screen
    expect(useStore.getState().workers).toBe(DEMO_WORKERS); // untouched, not replaced by anything invented
    expect(fetchImpl).toHaveBeenCalledTimes(1);
    dispose();
  });

  it("a malformed roster ⇒ bad_payload (fail loud, not a retry)", async () => {
    const bad = vi.fn(async () => new Response(JSON.stringify({ items: [{ nope: 1 }] }), { status: 200 }));
    const d2 = startLiveSession({ fetchImpl: bad });
    await settle();
    expect(useStore.getState().live).toEqual({ state: "error", message: "bad_payload" });
    expect(bad).toHaveBeenCalledTimes(1);
    d2();
  });

  it("dispose aborts the stream and later events never touch the store", async () => {
    const { fetchImpl, streams } = makeFetch();
    const dispose = startLiveSession({ fetchImpl, now: () => 5 });
    await settle();
    dispose();
    createDemoAdapter().connect();
    const after = useStore.getState();
    expect(after.live).toEqual({ state: "disconnected" });
    expect(after.workers).toBe(DEMO_WORKERS);
    expect(after.liveStates).toEqual({});
    expect(after.liveSummary).toBeNull();
    expect(() => streams[0].push(frame("run.created", { run_id: "r9", data: { workflow_id: "wf_1" } }, 9))).toThrow();
    await settle();
    expect(useStore.getState().liveStates).toEqual({});
  });
});

describe("useLiveAdapter (hook)", () => {
  it("follows store.mode: demo connects the demo adapter, live starts the session, back to demo resets", async () => {
    const realFetch = globalThis.fetch;
    const { fetchImpl } = makeFetch();
    globalThis.fetch = fetchImpl as unknown as typeof fetch;
    try {
      const { unmount } = renderHook(() => useLiveAdapter());
      expect(useStore.getState().live.state).toBe("disconnected");
      expect(fetchImpl).not.toHaveBeenCalled();
      useStore.getState().setMode("live");
      await settle();
      expect(fetchImpl).toHaveBeenCalled();
      expect(useStore.getState().live.state).toBe("connected");
      expect(useStore.getState().workers.map((w) => w.id)).toEqual(["A", "B"]);
      useStore.getState().setMode("demo");
      await settle();
      expect(useStore.getState().live).toEqual({ state: "disconnected" });
      expect(useStore.getState().workers).toBe(DEMO_WORKERS);
      unmount();
    } finally {
      globalThis.fetch = realFetch;
    }
  });
});

// ── LIVEFIX: every source degrades on its own, never the whole session ──────────────────────────────

const countOf = (calls: { url: string }[], path: string) => calls.filter((c) => c.url.split("?")[0] === `/bff/api${path}`).length;
const issues = () => useLiveSources.getState().issues;
const fakeTimers = () => vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
/** The office as a user with only part of the rights sees it: connected, the roster in, the feed published. */
function expectOfficeUp() {
  const s = useStore.getState();
  expect(s.live.state).toBe("connected");
  expect(s.workers.map((w) => w.id)).toEqual(["A", "B"]);
  expect(s.liveFeed).not.toBeNull();
}

describe("startLiveSession: summary", () => {
  it("403 ⇒ cost N/A with a reason, the session stays up, runs / approvals / stream all work, and it is not asked again", async () => {
    fakeTimers();
    const { fetchImpl, streams, calls } = makeFetch({ summaryStatus: 403 });
    const dispose = startLiveSession({ fetchImpl, now: () => 1_000, jitter: () => 0 });
    await settle();
    expectOfficeUp();
    const s = useStore.getState();
    expect(s.liveSummary).toBeNull(); // never made up
    expect(s.liveFeed!.items.map((i) => i.id)).toEqual(["r0"]);
    expect(s.liveFeed!.missing.has("summary")).toBe(true);
    for (const f of ["runs", "approvals", "stream"] as const) expect(s.liveFeed!.missing.has(f)).toBe(false);
    expect(issues()).toEqual({ summary: "forbidden" });
    expect(streams).toHaveLength(1);
    vi.advanceTimersByTime(120_000);
    await settle();
    expect(countOf(calls, "/metrics/value/summary")).toBe(1);
    expect(countOf(calls, "/v2/runs")).toBeGreaterThan(1); // the others keep their period
    dispose();
  });

  it("401 ⇒ the login redirect and every read stops", async () => {
    fakeTimers();
    const { fetchImpl, calls } = makeFetch({ summaryStatus: 401 });
    const onUnauthorized = vi.fn();
    const dispose = startLiveSession({ fetchImpl, now: () => 1_000, jitter: () => 0, onUnauthorized });
    await settle();
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
    expect(useStore.getState().live.state).not.toBe("error");
    const before = calls.length;
    vi.advanceTimersByTime(120_000);
    await settle();
    expect(calls).toHaveLength(before);
    dispose();
  });

  it.each<[string, (path: string, n: number) => Fail]>([
    ["503", (p, n) => (p === "/metrics/value/summary" && n <= 2 ? 503 : undefined)],
    ["network", (p, n) => (p === "/metrics/value/summary" && n <= 2 ? "network" : undefined)],
  ])("%s ⇒ N/A and retried with backoff + jitter until it reads; the rest of the office is not waiting for it", async (_n, failWhen) => {
    fakeTimers();
    const { fetchImpl, calls } = makeFetch({ failWhen });
    const dispose = startLiveSession({ fetchImpl, now: () => 1_000, jitter: () => 0 });
    await settle();
    expectOfficeUp();
    expect(useStore.getState().liveSummary).toBeNull();
    expect(useStore.getState().liveFeed!.missing.has("summary")).toBe(true);
    expect(issues()).toEqual({ summary: "unavailable" });
    expect(countOf(calls, "/v2/runs")).toBe(1); // the feed did not wait for the summary
    vi.advanceTimersByTime(500); // 1st wait: 1 s base, jitter 0
    await settle();
    expect(countOf(calls, "/metrics/value/summary")).toBe(2);
    expect(useStore.getState().liveSummary).toBeNull();
    vi.advanceTimersByTime(1_000); // 2nd wait: 2 s base
    await settle();
    expect(countOf(calls, "/metrics/value/summary")).toBe(3);
    expect(useStore.getState().liveSummary).toMatchObject({ costUsd: 3.5 });
    expect(useStore.getState().liveFeed!.missing.has("summary")).toBe(false);
    expect(issues()).toEqual({});
    dispose();
  });

  it("404 or a body of the wrong shape ⇒ N/A, no retry loop", async () => {
    fakeTimers();
    const a = makeFetch({ summaryStatus: 404 });
    const d1 = startLiveSession({ fetchImpl: a.fetchImpl, now: () => 1_000, jitter: () => 0 });
    await settle();
    expectOfficeUp();
    expect(issues()).toEqual({ summary: "unavailable" });
    vi.advanceTimersByTime(300_000);
    await settle();
    expect(countOf(a.calls, "/metrics/value/summary")).toBe(1);
    d1();
  });
});

describe("startLiveSession: roster", () => {
  it("403 ⇒ an empty office (nothing made up), runs and approvals still read, the reason is shown", async () => {
    const { fetchImpl, streams } = makeFetch({ workersStatus: 403 });
    const dispose = startLiveSession({ fetchImpl, now: () => 1_000, jitter: () => 0 });
    await settle();
    const s = useStore.getState();
    expect(s.live.state).toBe("connected");
    expect(s.workers).toEqual([]);
    expect(s.liveFeed!.items.map((i) => [i.id, i.groupId])).toEqual([["r0", null]]); // department not known without a roster
    expect(s.liveSummary).toMatchObject({ costUsd: 3.5 });
    expect(issues()).toEqual({ workers: "forbidden" });
    expect(streams).toHaveLength(1);
    dispose();
  });

  it("503 ⇒ the connection shows the error while it retries with backoff, then the office comes up", async () => {
    fakeTimers();
    const { fetchImpl, calls } = makeFetch({ failWhen: (p, n) => (p === "/workers" && n <= 2 ? 503 : undefined) });
    const dispose = startLiveSession({ fetchImpl, now: () => 1_000, jitter: () => 0 });
    await settle();
    expect(useStore.getState().live).toEqual({ state: "error", message: "http_503" });
    expect(issues()).toEqual({ workers: "unavailable" });
    expect(countOf(calls, "/v2/runs")).toBe(0);
    vi.advanceTimersByTime(500);
    await settle();
    expect(countOf(calls, "/workers")).toBe(2);
    vi.advanceTimersByTime(1_000);
    await settle();
    expect(countOf(calls, "/workers")).toBe(3);
    expectOfficeUp();
    expect(issues()).toEqual({});
    dispose();
  });

  it("follows next_cursor to the end of the roster", async () => {
    const pages: Record<string, ReturnType<NonNullable<FetchOpts["workersPages"]>>> = {
      "": { items: [roster[0]], next_cursor: "c 1", has_more: true },
      "c 1": { items: [roster[1]], next_cursor: null, has_more: false },
    };
    const { fetchImpl, calls } = makeFetch({ workersPages: (c) => pages[c] });
    const dispose = startLiveSession({ fetchImpl, now: () => 1_000, jitter: () => 0 });
    await settle();
    expectOfficeUp();
    expect(calls.filter((c) => c.url.includes("/workers?")).map((c) => c.url)).toEqual(["/bff/api/workers?limit=50", "/bff/api/workers?limit=50&cursor=c%201"]);
    expect(issues()).toEqual({});
    dispose();
  });

  it(`reads at most ${WORKERS_MAX_PAGES} pages and says the roster is partial`, async () => {
    const { fetchImpl, calls } = makeFetch({
      workersPages: (c) => ({ items: [{ ...roster[0], worker_id: `W${c.length}` }], next_cursor: `${c}x`, has_more: true }),
    });
    const dispose = startLiveSession({ fetchImpl, now: () => 1_000, jitter: () => 0 });
    await settle(12);
    expect(countOf(calls, "/workers")).toBe(WORKERS_MAX_PAGES);
    expect(useStore.getState().workers).toHaveLength(WORKERS_MAX_PAGES);
    expect(useStore.getState().live.state).toBe("connected");
    expect(issues()).toEqual({ workers: "partial" });
    dispose();
  });

  it("a cursor that does not advance stops the paging (no loop) and says partial", async () => {
    const { fetchImpl, calls } = makeFetch({
      workersPages: (c) => ({ items: [{ ...roster[0], worker_id: `W${c.length}` }], next_cursor: "same", has_more: true }),
    });
    const dispose = startLiveSession({ fetchImpl, now: () => 1_000, jitter: () => 0 });
    await settle(12);
    expect(countOf(calls, "/workers")).toBe(2);
    expect(issues()).toEqual({ workers: "partial" });
    dispose();
  });

  it("a later page failing keeps the people already read and says partial", async () => {
    fakeTimers();
    const { fetchImpl, calls } = makeFetch({
      workersPages: (c) => (c === "" ? { items: [roster[0]], next_cursor: "c1", has_more: true } : { items: [roster[1]], next_cursor: null, has_more: false }),
      failWhen: (p, n) => (p === "/workers" && n >= 2 ? 500 : undefined),
    });
    const dispose = startLiveSession({ fetchImpl, now: () => 1_000, jitter: () => 0 });
    await settle();
    for (let i = 0; i < 4; i++) { vi.advanceTimersByTime(5_000); await settle(); }
    expect(countOf(calls, "/workers")).toBe(4); // page 1 + three tries of page 2
    expect(useStore.getState().workers.map((w) => w.id)).toEqual(["A"]);
    expect(useStore.getState().live.state).toBe("connected");
    expect(issues()).toEqual({ workers: "partial" });
    dispose();
  });
});

describe("startLiveSession: runs and approvals", () => {
  it("runs 403 ⇒ runs N/A with a reason, approvals still read, runs not asked again", async () => {
    fakeTimers();
    const { fetchImpl, calls } = makeFetch({ runsStatus: 403 });
    const dispose = startLiveSession({ fetchImpl, now: () => 1_000, jitter: () => 0 });
    await settle();
    expectOfficeUp();
    const feed = useStore.getState().liveFeed!;
    expect(feed.missing.has("runs")).toBe(true);
    expect(feed.missing.has("approvals")).toBe(false);
    expect(issues()).toEqual({ runs: "forbidden" });
    vi.advanceTimersByTime(90_000);
    await settle();
    expect(countOf(calls, "/v2/runs")).toBe(1);
    expect(countOf(calls, "/approvals")).toBeGreaterThan(1);
    dispose();
  });

  it("approvals 403 ⇒ approvals N/A with a reason, the runs stay in the feed", async () => {
    const { fetchImpl } = makeFetch({ approvalsStatus: 403 });
    const dispose = startLiveSession({ fetchImpl, now: () => 1_000, jitter: () => 0 });
    await settle();
    expectOfficeUp();
    const feed = useStore.getState().liveFeed!;
    expect(feed.missing.has("approvals")).toBe(true);
    expect(feed.missing.has("runs")).toBe(false);
    expect(feed.items.map((i) => [i.id, i.status])).toEqual([["r0", "waiting_approval"]]); // the run says so itself
    expect(feed.items[0].waitingSince).toBeNull(); // no approval read ⇒ no wait time made up
    expect(issues()).toEqual({ approvals: "forbidden" });
    dispose();
  });

  it.each([["runs", "/v2/runs"], ["approvals", "/approvals"]])("%s 401 ⇒ the login redirect and the reads stop", async (_n, path) => {
    fakeTimers();
    const { fetchImpl, calls } = makeFetch({ failWhen: (p) => (p === path ? 401 : undefined) });
    const onUnauthorized = vi.fn();
    const dispose = startLiveSession({ fetchImpl, now: () => 1_000, jitter: () => 0, onUnauthorized });
    await settle();
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
    expect(useStore.getState().live.state).not.toBe("error");
    const before = calls.length;
    vi.advanceTimersByTime(120_000);
    await settle();
    expect(calls).toHaveLength(before);
    dispose();
  });

  it("5xx on approvals ⇒ N/A and retried in well under 30 s", async () => {
    fakeTimers();
    const { fetchImpl, calls } = makeFetch({ failWhen: (p, n) => (p === "/approvals" && n === 1 ? 502 : undefined) });
    const dispose = startLiveSession({ fetchImpl, now: () => 1_000, jitter: () => 0 });
    await settle();
    expect(useStore.getState().liveFeed!.missing.has("approvals")).toBe(true);
    expect(issues()).toEqual({ approvals: "unavailable" });
    vi.advanceTimersByTime(500);
    await settle();
    expect(countOf(calls, "/approvals")).toBe(2);
    expect(useStore.getState().liveFeed!.missing.has("approvals")).toBe(false);
    expect(issues()).toEqual({});
    dispose();
  });
});

describe("startLiveSession: event stream", () => {
  it("403 ⇒ no live events, a reason, and the office keeps working from the 30 s reads; the stream is not retried", async () => {
    fakeTimers();
    const { fetchImpl, calls, streams } = makeFetch({ streamStatus: 403 });
    const dispose = startLiveSession({ fetchImpl, now: () => 1_000, jitter: () => 0 });
    await settle();
    expectOfficeUp();
    expect(streams).toHaveLength(0);
    expect(useStore.getState().liveFeed!.missing.has("stream")).toBe(true);
    expect(useStore.getState().liveFeed!.items.map((i) => i.id)).toEqual(["r0"]);
    expect(issues()).toEqual({ stream: "forbidden" });
    vi.advanceTimersByTime(60_000);
    await settle();
    expect(countOf(calls, "/runs/stream")).toBe(1);
    expect(useStore.getState().live.state).toBe("connected");
    dispose();
  });

  it("401 ⇒ the login redirect", async () => {
    const { fetchImpl } = makeFetch({ streamStatus: 401 });
    const onUnauthorized = vi.fn();
    const dispose = startLiveSession({ fetchImpl, now: () => 1_000, jitter: () => 0, onUnauthorized });
    await settle();
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
    expect(useStore.getState().live.state).not.toBe("error");
    dispose();
  });

  it("a 401 after the first reads (the cookie expired mid-session) goes to the login redirect, once, back to the current page", async () => {
    fakeTimers();
    const { redirectToLogin: actualRedirect } = await vi.importActual<typeof import("./session")>("./session");
    const loc = { pathname: "/living-enterprise/economy", search: "?a=1", hash: "", replace: vi.fn() };
    const { fetchImpl, calls } = makeFetch({ failWhen: (p, n) => (p === "/v2/runs" && n >= 2 ? 401 : undefined) });
    const dispose = startLiveSession({
      fetchImpl, now: () => 1_000, jitter: () => 0,
      onUnauthorized: () => actualRedirect({ location: loc, base: "/living-enterprise/" }),
    });
    await settle();
    expect(loc.replace).not.toHaveBeenCalled(); // the first reads were fine
    vi.advanceTimersByTime(LIVE_REFRESH_MS);
    await settle();
    expect(loc.replace).toHaveBeenCalledTimes(1);
    expect(loc.replace).toHaveBeenCalledWith("/login?next=%2Fliving-enterprise%2Feconomy%3Fa%3D1");
    const before = calls.length;
    vi.advanceTimersByTime(120_000);
    await settle();
    expect(calls).toHaveLength(before);
    dispose();
  });

  it("without a stub the default is the login redirect (session.ts redirectToLogin)", async () => {
    vi.mocked(redirectToLogin).mockClear();
    const { fetchImpl } = makeFetch({ workersStatus: 401 });
    const dispose = startLiveSession({ fetchImpl });
    await settle();
    expect(redirectToLogin).toHaveBeenCalledTimes(1);
    dispose();
  });

  it("Demo Mode never reads the platform, so it never redirects", async () => {
    vi.mocked(redirectToLogin).mockClear();
    const { fetchImpl } = makeFetch({ workersStatus: 401 });
    const realFetch = globalThis.fetch;
    globalThis.fetch = fetchImpl as unknown as typeof fetch;
    try {
      const { unmount } = renderHook(() => useLiveAdapter());
      await settle();
      expect(useStore.getState().mode).toBe("demo");
      expect(fetchImpl).not.toHaveBeenCalled();
      expect(redirectToLogin).not.toHaveBeenCalled();
      unmount();
    } finally {
      globalThis.fetch = realFetch;
    }
  });
  it("5xx ⇒ N/A with a reason while it retries with backoff, then open again", async () => {
    fakeTimers();
    const { fetchImpl, streams } = makeFetch({ failWhen: (p, n) => (p === "/runs/stream" && n === 1 ? 503 : undefined) });
    const dispose = startLiveSession({ fetchImpl, now: () => 1_000, jitter: () => 0 });
    await settle();
    expect(useStore.getState().liveFeed!.missing.has("stream")).toBe(true);
    expect(issues()).toEqual({ stream: "unavailable" });
    vi.advanceTimersByTime(1_000);
    await settle();
    expect(streams).toHaveLength(1);
    expect(useStore.getState().liveFeed!.missing.has("stream")).toBe(false);
    expect(issues()).toEqual({});
    dispose();
  });
});

describe("startLiveSession: a user with only part of the rights", () => {
  it("403 on summary and stream: runs, approvals and the roster are all there, cost and live events are N/A", async () => {
    fakeTimers();
    const { fetchImpl } = makeFetch({ summaryStatus: 403, streamStatus: 403 });
    const dispose = startLiveSession({ fetchImpl, now: () => 1_000, jitter: () => 0 });
    await settle();
    expectOfficeUp();
    const s = useStore.getState();
    expect(s.liveFeed!.items.map((i) => [i.id, i.status])).toEqual([["r0", "waiting_approval"]]);
    expect(s.liveFeed!.items[0].waitingSince).toBe(Date.parse("2026-11-06T08:30:00+07:00"));
    expect([...s.liveFeed!.missing].filter((f) => f === "summary" || f === "stream").sort()).toEqual(["stream", "summary"]);
    expect(s.liveSummary).toBeNull();
    expect(issues()).toEqual({ summary: "forbidden", stream: "forbidden" });
    dispose();
    expect(issues()).toEqual({}); // leaving Live clears the reasons
  });
});
