import { afterEach, describe, expect, it, vi } from "vitest";
import { ASSUMABLE_FIELDS, type Actor, type AssumptionSet, type WorkFeed, type WorkItem } from "@/domain/types";
import { applyAssumptions, provenanceOf } from "@/domain/assumptions";
import { delayRateOf } from "@/domain/delay";
import { slaTargetsOf } from "@/domain/forecast";
import { signalsOf, waitsOf, COMPANY } from "@/engine/signals";
import { mapDepartment, mapSummary, mapWorkers, type PortalWorker, type RunGroupIndex } from "./liveMapping";
import { ALWAYS_MISSING, LIVE_REFRESH_MS, applyRunEvent, buildLiveFeed, missingOf, startLiveFeed, type LiveReads } from "./liveFeed";
import type { PortalApproval } from "./liveApprovals";
import type { RunsRead } from "./liveRuns";
import { SseHttpError } from "./liveSse";

const groups: RunGroupIndex = new Map([["wf_fin", { workerIds: ["A"], groupId: "finance" }]]);
const NOW = Date.parse("2026-11-08T10:00:00+07:00");
const iso = (ms: number) => new Date(ms).toISOString();
const item = (over: Partial<WorkItem> = {}): WorkItem => ({
  id: "r1", groupId: "finance", workerIds: ["A"], status: "running", createdAt: NOW - 600_000, startedAt: NOW - 600_000, finishedAt: null, waitingSince: null, workflowId: "wf_fin", ...over,
});
const runsRead = (items: WorkItem[], historyFrom: number | null = null): RunsRead => ({ items, historyFrom, unknownStatuses: {} });
const allRead: LiveReads = { runs: runsRead([]), approvals: [], summary: true, stream: true };
const roster: Actor[] = [{ id: "A", department: "finance", baseState: "IDLE" }];
const SET: AssumptionSet = {
  version: 2, savedAt: "2026-11-08", enteredByRole: "Giám đốc", slaTarget: { finance: "17:30" },
  delayRatePerHourUsd: { finance: 40 }, teamCostUsdPerMonth: { finance: 9_000 }, setupCostUsdPerWorker: 1_200,
};

afterEach(() => { vi.useRealTimers(); });

describe("missingOf / buildLiveFeed", () => {
  it("everything read ⇒ only the four assumable fields and waitData are missing", () => {
    expect([...missingOf(allRead)].sort()).toEqual([...ASSUMABLE_FIELDS, "waitData"].sort());
    expect(ALWAYS_MISSING).toEqual([...ASSUMABLE_FIELDS, "waitData"]);
  });

  it.each<[string, Partial<LiveReads>]>([
    ["runs", { runs: null }],
    ["approvals", { approvals: null }],
    ["summary", { summary: false }],
    ["stream", { stream: false }],
  ])("%s not read ⇒ that field missing", (field, patch) => {
    expect(missingOf({ ...allRead, ...patch }).has(field as never)).toBe(true);
  });

  it("builds a Live feed: runs with approvals on them, historyFrom from the runs read, no table on it", () => {
    const appr: PortalApproval = { approval_id: "a", run_id: "r1", step_id: "s", status: "pending", created_at: iso(NOW - 3_600_000), approver_role: "Kế toán trưởng" };
    const feed = buildLiveFeed({ ...allRead, runs: runsRead([item()], NOW - 7_200_000), approvals: [appr] }, NOW);
    expect(feed).toMatchObject({ mode: "live", asOf: NOW, historyFrom: NOW - 7_200_000, assumptions: null });
    expect(feed.items[0]).toMatchObject({ status: "waiting_approval", waitingSince: NOW - 3_600_000 });
    expect(buildLiveFeed({ ...allRead, runs: null }, NOW)).toMatchObject({ items: [], historyFrom: null });
  });
});

describe("§Design field table: every row has its N/A", () => {
  const feedOf = (reads: Partial<LiveReads>, items: WorkItem[] = []) => buildLiveFeed({ ...allRead, runs: runsRead(items), ...reads }, NOW);

  it("GET /workers: org_unit null ⇒ department not known (null); ok_rate null ⇒ no run counts (capacity per worker N/A)", () => {
    expect(mapDepartment(null)).toBeNull();
    const w: PortalWorker = { worker_id: "X", display_name: "X", job_role: null, org_unit: null, status: "active", delegation_level: 1, workflows: [], usage: { runs_30d: 12, ok_rate: null, last_run_at: null }, open_issues: 0 };
    const [mapped] = mapWorkers([w], { from: "2026-10-09", to: "2026-11-08" });
    expect(mapped.department).toBeNull();
    expect(mapped.stats).toMatchObject({ tasksCompleted: 0, tasksFailed: 0, provenance: "measured", reported: ["workflows"] });
  });

  it("GET /v2/runs: a run without a timestamp is left out of the rate; workflow_id null ⇒ no department", () => {
    const feed = feedOf({}, [item({ id: "a", createdAt: null, startedAt: null }), item({ id: "b", groupId: null, workflowId: null })]);
    const s = signalsOf(feed, roster, NOW);
    expect(s.finance.arrivalsPerHour).toBeNull(); // its only item has no time: N/A, not 0
    expect(s[COMPANY].arrivalsPerHour).toBe(1); // b arrived 10 min ago, W = 60 min
    expect(s[COMPANY].wip).toBe(2);
    expect(feed.items.find((i) => i.id === "b")?.groupId).toBeNull();
  });

  it("GET /v2/runs failing ⇒ runs missing: every rate, error rate and overload N/A", () => {
    const s = signalsOf(feedOf({ runs: null }), roster, NOW);
    expect(s[COMPANY]).toMatchObject({ arrivalsPerHour: null, throughputPerHour: null, errorRate: null, overload: null });
  });

  it("GET /approvals: created_at null ⇒ the wait is N/A; failing ⇒ no approval wait listed", () => {
    const pending: PortalApproval = { approval_id: "a", run_id: "r1", step_id: "s", status: "pending", created_at: null, approver_role: null };
    const feed = feedOf({ approvals: [pending] }, [item()]);
    expect(feed.items[0]).toMatchObject({ status: "waiting_approval", waitingSince: null, approverRole: null });
    expect(waitsOf(feed, NOW)).toEqual([]);
    const failed = feedOf({ approvals: null }, [item({ status: "waiting_approval", waitingSince: NOW - 60_000 })]);
    expect(failed.missing.has("approvals")).toBe(true);
    expect(waitsOf(failed, NOW)).toEqual([]);
  });

  it("GET /metrics/value/summary: a platform null stays null (N/A); not read ⇒ summary missing", () => {
    const s = mapSummary({ window: { from: "2026-10-09", to: "2026-11-08" }, cost_value: { cost_usd: 3, input_tokens: 0, output_tokens: 0, hours_saved: null, value_usd: null, net_value_usd: null, roi_ratio: null } });
    expect(s).toMatchObject({ hoursSaved: null, valueUsd: null, netValueUsd: null, roiRatio: null });
    expect(feedOf({ summary: false }).missing.has("summary")).toBe(true);
  });

  it("SSE /runs/stream dropped ⇒ stream missing, nothing interpolated", () => {
    expect(feedOf({ stream: false }).missing.has("stream")).toBe(true);
  });

  it("assumption table empty ⇒ SLA target, delay rate, team cost and setup cost N/A; filled ⇒ 'assumed'", () => {
    const empty = applyAssumptions(feedOf({}), null);
    for (const f of ASSUMABLE_FIELDS) expect(empty.missing.has(f)).toBe(true);
    expect(delayRateOf(empty, "finance", null)).toEqual({ ratePerHourUsd: null, provenance: "measured" });
    expect(slaTargetsOf(empty, {})).toEqual({});
    const filled = applyAssumptions(feedOf({}), SET);
    for (const f of ASSUMABLE_FIELDS) expect(filled.missing.has(f)).toBe(false);
    expect(delayRateOf(filled, "finance", null)).toEqual({ ratePerHourUsd: 40, provenance: "assumed" });
    expect(delayRateOf(filled, "hr", null).ratePerHourUsd).toBeNull(); // empty cell ⇒ that department N/A
    expect(provenanceOf("live", true)).toBe("assumed");
  });

  it("not on the platform: waiting for data is always N/A in Live, even with a table", () => {
    const feed = applyAssumptions(feedOf({}, [item({ status: "waiting_data", waitingSince: NOW - 60_000 })]), SET);
    expect(feed.missing.has("waitData")).toBe(true);
    expect(waitsOf(feed, NOW)).toEqual([]);
  });
});

describe("applyRunEvent", () => {
  const env = (event: string, extra: Record<string, unknown> = {}) => ({ event, run_id: "r1", ts: iso(NOW), ...extra });

  it("run.created of a new run adds a running item at the event time, with its department", () => {
    const out = applyRunEvent([], env("run.created", { run_id: "r9", data: { workflow_id: "wf_fin" } }), groups, 0);
    expect(out).toEqual([{ id: "r9", groupId: "finance", workerIds: ["A"], status: "running", createdAt: NOW, startedAt: NOW, finishedAt: null, waitingSince: null, workflowId: "wf_fin" }]);
    const unknownWf = applyRunEvent([], env("run.created", { run_id: "r8", data: { workflow_id: "nope" } }), groups, 0);
    expect(unknownWf[0]).toMatchObject({ groupId: null, workerIds: [] });
  });

  it.each<[string, WorkItem["status"], Partial<WorkItem>]>([
    ["run.succeeded", "done", { finishedAt: NOW, waitingSince: null }],
    ["run.failed", "failed", { finishedAt: NOW }],
    ["run.degraded", "failed", { finishedAt: NOW }],
    ["run.cancelled", "failed", { finishedAt: NOW }],
    ["run.awaiting_approval", "waiting_approval", { waitingSince: NOW, finishedAt: null }],
    ["run.awaiting_login", "waiting_login", { waitingSince: NOW }],
    ["run.login_resolved", "running", { waitingSince: null }],
    ["run.running", "running", {}],
  ])("%s ⇒ %s", (event, status, fields) => {
    const start = item({ status: event === "run.running" ? "queued" : "running" });
    const [out] = applyRunEvent([start], env(event), groups, 0);
    expect(out).toMatchObject({ status, ...fields });
  });

  it("uses the arrival time when the envelope has no usable ts", () => {
    const [out] = applyRunEvent([item()], { event: "run.succeeded", run_id: "r1" }, groups, 1234);
    expect(out.finishedAt).toBe(1234);
  });

  it("leaving an approval wait drops the approver", () => {
    const waiting = item({ status: "waiting_approval", waitingSince: NOW - 1, approverRole: { vi: "Giám đốc", en: "Giám đốc" } });
    const [out] = applyRunEvent([waiting], env("run.running"), groups, 0);
    expect(out.approverRole).toBeUndefined();
  });

  it("changes nothing (same array) for step events, unknown verbs, no run id, the same status, or a never-seen run", () => {
    const items = [item()];
    expect(applyRunEvent(items, env("step.failed"), groups, 0)).toBe(items);
    expect(applyRunEvent(items, env("run.summary"), groups, 0)).toBe(items);
    expect(applyRunEvent(items, env("run.handoff"), groups, 0)).toBe(items);
    expect(applyRunEvent(items, { event: "run.succeeded" }, groups, 0)).toBe(items);
    expect(applyRunEvent(items, env("run.running"), groups, 0)).toBe(items);
    expect(applyRunEvent(items, env("run.succeeded", { run_id: "zzz" }), groups, 0)).toBe(items);
  });

  it("reads the run id from data when the envelope has none", () => {
    const [out] = applyRunEvent([item()], { event: "run.succeeded", data: { run_id: "r1" }, ts: iso(NOW) }, groups, 0);
    expect(out.status).toBe("done");
  });
});

/** A fake BFF behind getJson: runs and approvals the test changes between reads. */
function fakeBff() {
  const state = { runs: [] as Record<string, unknown>[], approvals: [] as PortalApproval[], runsFail: false, approvalsFail: false };
  const paths: string[] = [];
  const waiting: (() => void)[] = [];
  let hold = false;
  const getJson = vi.fn(async (path: string) => {
    paths.push(path);
    if (hold) await new Promise<void>((r) => { waiting.push(r); });
    if (path.startsWith("/v2/runs")) {
      if (state.runsFail) throw new Error("http_403");
      return { items: state.runs, page: 1, page_size: 100, total: state.runs.length };
    }
    if (state.approvalsFail) throw new Error("network");
    return state.approvals;
  });
  return { state, paths, getJson, holdNext: () => { hold = true; }, release: () => { hold = false; waiting.splice(0).forEach((r) => r()); } };
}
const flush = async () => { for (let i = 0; i < 30; i++) await Promise.resolve(); };
const brief = (over: Record<string, unknown> = {}) => ({ run_id: "r1", workflow_id: "wf_fin", status: "running", started_at: iso(NOW - 600_000), finished_at: null, ...over });

describe("startLiveFeed", () => {
  it("reads at once and every 30 s after the previous read, publishing each time", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const bff = fakeBff();
    bff.state.runs = [brief()];
    const feeds: WorkFeed[] = [];
    const s = startLiveFeed({ getJson: bff.getJson, groups, now: () => NOW, publish: (f) => feeds.push(f), summary: true });
    await flush();
    expect(bff.paths).toEqual(["/v2/runs?page=1&page_size=100", "/approvals?status=pending"]);
    expect(feeds).toHaveLength(1);
    expect(feeds[0].items.map((i) => i.id)).toEqual(["r1"]);
    expect(feeds[0].missing.has("stream")).toBe(true); // not open yet
    bff.state.runs = [brief({ status: "succeeded", finished_at: iso(NOW) })];
    vi.advanceTimersByTime(LIVE_REFRESH_MS - 1);
    await flush();
    expect(bff.paths).toHaveLength(2);
    vi.advanceTimersByTime(1);
    await flush();
    expect(bff.paths).toHaveLength(4);
    expect(feeds.at(-1)!.items[0].status).toBe("done");
    s.dispose();
    vi.advanceTimersByTime(LIVE_REFRESH_MS * 3);
    await flush();
    expect(bff.paths).toHaveLength(4);
  });

  it("a failing read marks only its field missing and keeps no stale numbers", async () => {
    const bff = fakeBff();
    bff.state.runs = [brief()];
    const feeds: WorkFeed[] = [];
    const s = startLiveFeed({ getJson: bff.getJson, groups, now: () => NOW, publish: (f) => feeds.push(f), summary: true });
    await flush();
    bff.state.runsFail = true;
    bff.state.approvalsFail = true;
    await s.refresh();
    const last = feeds.at(-1)!;
    expect(last.items).toEqual([]);
    expect(last.missing.has("runs")).toBe(true);
    expect(last.missing.has("approvals")).toBe(true);
    expect(last.historyFrom).toBeNull();
    s.dispose();
  });

  it("applies SSE events between reads, replays those seen during a read on its result, follows the stream state", async () => {
    const bff = fakeBff();
    const feeds: WorkFeed[] = [];
    let clock = NOW;
    const s = startLiveFeed({ getJson: bff.getJson, groups, now: () => clock, publish: (f) => feeds.push(f), summary: true });
    await flush();
    s.setStream(true);
    expect(feeds.at(-1)!.missing.has("stream")).toBe(false);
    clock = NOW + 1_000;
    s.onEvent({ event: "run.created", run_id: "r5", data: { workflow_id: "wf_fin" }, ts: iso(NOW + 1_000) });
    expect(feeds.at(-1)!).toMatchObject({ asOf: NOW + 1_000, items: [{ id: "r5", status: "running", groupId: "finance" }] });
    // A read in flight: the platform has not seen r5 finish; the event arrives meanwhile and must survive the read.
    bff.state.runs = [brief({ run_id: "r5", started_at: iso(NOW + 1_000) })];
    bff.holdNext();
    const pending = s.refresh();
    await flush();
    s.onEvent({ event: "run.succeeded", run_id: "r5", ts: iso(NOW + 2_000) });
    bff.release();
    await pending;
    await flush();
    expect(feeds.at(-1)!.items).toMatchObject([{ id: "r5", status: "done", finishedAt: NOW + 2_000 }]);
    s.setStream(false);
    expect(feeds.at(-1)!.missing.has("stream")).toBe(true);
    const before = feeds.length;
    s.onEvent({ event: "kb.indexed" }); // a frame means the stream is open again, even if it changes nothing
    expect(feeds.length).toBe(before + 1);
    expect(feeds.at(-1)!.missing.has("stream")).toBe(false);
    s.onEvent({ event: "kb.indexed" });
    expect(feeds.length).toBe(before + 1);
    s.dispose();
    s.onEvent({ event: "run.created", run_id: "r6" });
    expect(feeds.length).toBe(before + 1);
  });

  it("reports an unknown status once per value", async () => {
    const bff = fakeBff();
    bff.state.runs = [brief({ status: "exploded" }), brief({ run_id: "r2", status: "exploded" })];
    const onUnknownStatus = vi.fn();
    const s = startLiveFeed({ getJson: bff.getJson, groups, now: () => NOW, publish: () => undefined, summary: true, onUnknownStatus });
    await flush();
    await s.refresh();
    expect(onUnknownStatus).toHaveBeenCalledTimes(1);
    expect(onUnknownStatus).toHaveBeenCalledWith("exploded", 2);
    s.dispose();
  });

  it("two refreshes at once share one read (reads never overlap)", async () => {
    const bff = fakeBff();
    const s = startLiveFeed({ getJson: bff.getJson, groups, now: () => NOW, publish: () => undefined, summary: false });
    const a = s.refresh();
    const b = s.refresh();
    expect(a).toBe(b);
    await a;
    expect(bff.paths).toHaveLength(2);
    s.dispose();
  });
});

// ── LIVEFIX: every source degrades on its own ───────────────────────────────────────────────────────

/** getJson whose `/v2/runs` and `/approvals` answer with a body or fail with an HTTP status / network error. */
function sources(opts: { runs?: number | "network"; approvals?: number | "network" } = {}) {
  const calls: string[] = [];
  const cfg = { ...opts };
  const fail = (v: number | "network" | undefined) => {
    if (v === "network") throw new TypeError("Failed to fetch");
    if (typeof v === "number") throw new SseHttpError(v, "x");
  };
  const getJson = vi.fn(async (path: string) => {
    calls.push(path);
    if (path.startsWith("/v2/runs")) { fail(cfg.runs); return { items: [brief()], page: 1, page_size: 100, total: 1 }; }
    fail(cfg.approvals);
    return [];
  });
  return { cfg, calls, getJson, runsCalls: () => calls.filter((c) => c.startsWith("/v2/runs")).length, approvalCalls: () => calls.filter((c) => c.startsWith("/approvals")).length };
}

describe("startLiveFeed: a source that fails does not take the others with it", () => {
  it.each([403, 500, 503, 404])("runs %i ⇒ runs N/A, approvals still read", async (status) => {
    const src = sources({ runs: status });
    const feeds: WorkFeed[] = [];
    const health = vi.fn();
    const s = startLiveFeed({ getJson: src.getJson, groups, now: () => NOW, publish: (f) => feeds.push(f), summary: true, onHealth: health });
    await flush();
    expect(feeds.at(-1)!.missing.has("runs")).toBe(true);
    expect(feeds.at(-1)!.missing.has("approvals")).toBe(false);
    expect(health).toHaveBeenCalledWith("runs", status === 403 ? "forbidden" : "unavailable");
    expect(health).toHaveBeenCalledWith("approvals", null);
    s.dispose();
  });

  it.each([403, 500, 503, 404])("approvals %i ⇒ approvals N/A, the runs are still in the feed", async (status) => {
    const src = sources({ approvals: status });
    const feeds: WorkFeed[] = [];
    const health = vi.fn();
    const s = startLiveFeed({ getJson: src.getJson, groups, now: () => NOW, publish: (f) => feeds.push(f), summary: true, onHealth: health });
    await flush();
    expect(feeds.at(-1)!.items.map((i) => i.id)).toEqual(["r1"]);
    expect(feeds.at(-1)!.missing.has("approvals")).toBe(true);
    expect(feeds.at(-1)!.missing.has("runs")).toBe(false);
    expect(health).toHaveBeenCalledWith("approvals", status === 403 ? "forbidden" : "unavailable");
    s.dispose();
  });

  it("a 403 source is not asked again; the other keeps its 30 s period", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const src = sources({ runs: 403 });
    const s = startLiveFeed({ getJson: src.getJson, groups, now: () => NOW, publish: () => undefined, summary: true });
    await flush();
    vi.advanceTimersByTime(LIVE_REFRESH_MS);
    await flush();
    vi.advanceTimersByTime(LIVE_REFRESH_MS);
    await flush();
    expect(src.runsCalls()).toBe(1);
    expect(src.approvalCalls()).toBe(3);
    s.dispose();
  });

  it("a 401 on any source ends the reads and tells the session (login flow), nothing else is published as read", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const src = sources({ approvals: 401 });
    const onUnauthorized = vi.fn();
    const s = startLiveFeed({ getJson: src.getJson, groups, now: () => NOW, publish: () => undefined, summary: true, onUnauthorized });
    await flush();
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
    expect(onUnauthorized.mock.calls[0][0]).toMatchObject({ status: 401 });
    vi.advanceTimersByTime(LIVE_REFRESH_MS * 3);
    await flush();
    expect(src.calls).toHaveLength(2); // no further reads
    s.dispose();
  });

  it.each<[string, number | "network"]>([["503", 503], ["500", 500], ["429", 429], ["network", "network"]])(
    "%s on runs ⇒ N/A and a retry sooner than 30 s, with backoff and jitter that grow, then back to 30 s once it reads",
    async (_name, failure) => {
      vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
      const src = sources({ runs: failure });
      const s = startLiveFeed({ getJson: src.getJson, groups, now: () => NOW, publish: () => undefined, summary: true, jitter: () => 0 });
      await flush();
      expect(src.runsCalls()).toBe(1);
      vi.advanceTimersByTime(499); // 1st retry: 1 s base, jitter 0 ⇒ 500 ms
      await flush();
      expect(src.runsCalls()).toBe(1);
      vi.advanceTimersByTime(1);
      await flush();
      expect(src.runsCalls()).toBe(2);
      vi.advanceTimersByTime(999); // 2nd retry: 2 s base ⇒ 1 s
      await flush();
      expect(src.runsCalls()).toBe(2);
      vi.advanceTimersByTime(1);
      await flush();
      expect(src.runsCalls()).toBe(3);
      src.cfg.runs = undefined;
      vi.advanceTimersByTime(2_000); // 3rd retry: 4 s base ⇒ 2 s, and it reads
      await flush();
      expect(src.runsCalls()).toBe(4);
      vi.advanceTimersByTime(LIVE_REFRESH_MS - 1);
      await flush();
      expect(src.runsCalls()).toBe(4);
      vi.advanceTimersByTime(1);
      await flush();
      expect(src.runsCalls()).toBe(5);
      s.dispose();
    },
  );

  it("the retry never waits longer than the normal period, and the jitter spreads the wait", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const src = sources({ runs: 503 });
    const s = startLiveFeed({ getJson: src.getJson, groups, now: () => NOW, publish: () => undefined, summary: true, jitter: () => 1 });
    await flush();
    vi.advanceTimersByTime(999);
    await flush();
    expect(src.runsCalls()).toBe(1); // jitter 1 ⇒ the full 1 s
    vi.advanceTimersByTime(1);
    await flush();
    expect(src.runsCalls()).toBe(2);
    for (let i = 0; i < 12; i++) { vi.advanceTimersByTime(LIVE_REFRESH_MS); await flush(); }
    expect(src.runsCalls()).toBeGreaterThanOrEqual(14); // at least one try per period while it keeps failing
    s.dispose();
  });

  it("a 403 is not retried fast", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const src = sources({ approvals: 403 });
    const s = startLiveFeed({ getJson: src.getJson, groups, now: () => NOW, publish: () => undefined, summary: true, jitter: () => 0 });
    await flush();
    vi.advanceTimersByTime(LIVE_REFRESH_MS - 1);
    await flush();
    expect(src.runsCalls()).toBe(1);
    s.dispose();
  });

  it("setSummary moves `summary` in and out of missing, and publishes", async () => {
    const src = sources();
    const feeds: WorkFeed[] = [];
    const s = startLiveFeed({ getJson: src.getJson, groups, now: () => NOW, publish: (f) => feeds.push(f), summary: false });
    await flush();
    expect(feeds.at(-1)!.missing.has("summary")).toBe(true);
    s.setSummary(true);
    expect(feeds.at(-1)!.missing.has("summary")).toBe(false);
    const n = feeds.length;
    s.setSummary(true);
    expect(feeds).toHaveLength(n); // no change, no publish
    s.setSummary(false);
    expect(feeds.at(-1)!.missing.has("summary")).toBe(true);
    s.dispose();
    s.setSummary(true);
    expect(feeds.at(-1)!.missing.has("summary")).toBe(true);
  });
});
