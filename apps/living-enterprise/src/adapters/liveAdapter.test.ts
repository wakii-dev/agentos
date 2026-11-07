import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderHook } from "@testing-library/react";
import { useStore } from "@/engine/store";
import { DEMO_WORKERS } from "@/demo/workers";
import { createDemoAdapter } from "./demoAdapter";
import { LIVE_STATE_HOLD_MS, errorCode, startLiveSession, useLiveAdapter } from "./liveAdapter";
import type { PortalWorker } from "./liveMapping";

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

function makeFetch(opts: { workersStatus?: number; summaryStatus?: number } = {}) {
  const streams: Stream[] = [];
  const calls: { url: string; init?: RequestInit }[] = [];
  const fetchImpl = vi.fn(async (url: string, init?: RequestInit): Promise<Response> => {
    calls.push({ url, init });
    if (url.endsWith("/workers?limit=50")) {
      const st = opts.workersStatus ?? 200;
      return new Response(st === 200 ? JSON.stringify({ items: roster, next_cursor: null, has_more: false }) : null, { status: st, statusText: "x" });
    }
    if (url.endsWith("/metrics/value/summary")) {
      const st = opts.summaryStatus ?? 200;
      return new Response(st === 200 ? JSON.stringify(summary) : null, { status: st, statusText: "x" });
    }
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

beforeEach(() => { useStore.setState(initial, true); });
afterEach(() => { vi.useRealTimers(); useStore.setState(initial, true); });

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
    expect(calls.map((c) => c.url)).toEqual(["/bff/api/workers?limit=50", "/bff/api/metrics/value/summary", "/bff/api/runs/stream"]);
    for (const c of calls) {
      expect(c.init?.method ?? "GET").toBe("GET");
      expect(c.init?.credentials).toBe("include");
      expect((c.init?.headers as Record<string, string>)["Accept-Language"]).toBe("vi");
    }
    expect(streams).toHaveLength(1);

    streams[0].push(frame("run.created", { run_id: "r1", data: { workflow_id: "wf_1" } }, 1));
    await settle();
    expect(useStore.getState().liveStates).toEqual({ A: "WORKING", B: "OFFLINE" }); // B is offline → never animates
    streams[0].push(frame("run.succeeded", { run_id: "r1", data: {} }, 2));
    await settle();
    expect(useStore.getState().liveStates.A).toBe("COMPLETED");
    vi.advanceTimersByTime(LIVE_STATE_HOLD_MS + 1);
    expect(useStore.getState().liveStates.A).toBe("IDLE");
    streams[0].push(frame("kb.something", { run_id: "zzz" }, 3)); // unknown → ignored, still a heartbeat
    await settle();
    expect(useStore.getState().liveStates.A).toBe("IDLE");
    expect(useStore.getState().live.state).toBe("connected");
    expect(fetchImpl).toHaveBeenCalledTimes(3);
    dispose();
  });

  it("401 on the roster ⇒ error state with the code, no simulated fallback", async () => {
    const { fetchImpl } = makeFetch({ workersStatus: 401 });
    const dispose = startLiveSession({ fetchImpl });
    await settle();
    expect(useStore.getState().live).toEqual({ state: "error", message: "unauthorized" });
    expect(useStore.getState().workers).toBe(DEMO_WORKERS); // untouched, not replaced by anything invented
    expect(fetchImpl).toHaveBeenCalledTimes(1);
    dispose();
  });

  it("403 on the summary ⇒ error, and a malformed roster ⇒ bad_payload", async () => {
    const a = makeFetch({ summaryStatus: 403 });
    const d1 = startLiveSession({ fetchImpl: a.fetchImpl });
    await settle();
    expect(useStore.getState().live).toEqual({ state: "error", message: "forbidden" });
    d1();
    useStore.setState(initial, true);
    const bad = vi.fn(async () => new Response(JSON.stringify({ items: [{ nope: 1 }] }), { status: 200 }));
    const d2 = startLiveSession({ fetchImpl: bad });
    await settle();
    expect(useStore.getState().live).toEqual({ state: "error", message: "bad_payload" });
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
