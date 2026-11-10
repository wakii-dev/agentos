/**
 * Doanh nghiệp tự quan sát (engine/watch.ts, spec R-27): proposals from the one signal layer, Demo's
 * Accounting scenario, the approval bottleneck, Live's table-only targets, and nothing sent anywhere.
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Actor, AssumptionSet, WorkFeed, WorkItem } from "@/domain/types";
import { FEED_FIELDS } from "@/domain/types";
import { projectMission } from "@/engine/projection";
import { demoFeedAt } from "@/demo/feed";
import { DEMO_MISSIONS, DEMO_MISSION_BY_ID } from "@/demo/missions";
import { DEMO_WORKERS } from "@/demo/workers";
import { DEMO_HUMANS } from "@/demo/humans";
import { onlineWorkersOf } from "@/demo/backlog";
import { EMPTY_LIVE_FEED } from "./feed";
import { useStore } from "./store";
import { demoWatchContext, liveWatchContext, watchContextOf, watchOf, type WatchContext } from "./watch";

const actors: Actor[] = [...DEMO_WORKERS, ...DEMO_HUMANS];
const feedAt = (missionId: string, tMs: number): WorkFeed => demoFeedAt(projectMission(DEMO_MISSION_BY_ID[missionId], actors, tMs, { ambient: true }));
const demoCtx = demoWatchContext(DEMO_WORKERS);

describe("watchOf, Demo: Accounting's 2 000 invoices", () => {
  it("gives exactly one proposal at the start of the hero mission: Finance, 2 more digital workers, with its numbers", () => {
    const r = watchOf(feedAt("m_today", 0), DEMO_WORKERS, demoCtx);
    expect(r.ready).toBe(true);
    expect(r.proposals).toHaveLength(1);
    const p = r.proposals[0];
    const n0 = onlineWorkersOf("finance").length;
    expect(p).toMatchObject({ groupId: "finance", provenance: "simulated", assumptions: null, unit: { vi: "hoá đơn", en: "invoices" } });
    expect(["add-workers", "move-workers"]).toContain(p.kind);
    expect(p.kind === "move-workers").toBe(!!p.evidence.donor && p.evidence.donor.workers >= 2);
    expect(p.evidence).toMatchObject({ slaTarget: "17:30", backlog: 2_000, arrivalsPerHour: 120, throughputPerHour: 1_800, extraWorkers: 2, approvalBottleneck: false, breach: true });
    // T0 = 2 000 / (1 800 − 120) h after 16:30 ⇒ about 17:41, 11 minutes past 17:30.
    expect(p.evidence.breachAt! - Date.parse("2026-11-06T16:30:00+07:00")).toBeCloseTo((2_000 / 1_680) * 3_600_000, -3);
    expect(p.evidence.lateHours! * 60).toBeCloseTo(11.4, 0);
    expect(p.change).toMatchObject({ groupId: "finance", workers: n0 + 2, capacity: 1 });
    expect(p.change.budgetUsd).toBeGreaterThan(0);
    // Every other department with workers is quiet, with a target and no risk.
    expect(r.quiet.every((q) => q.status === "ok")).toBe(true);
    expect(r.quiet.map((q) => q.groupId)).not.toContain("finance");
  });

  it.each(Array.from({ length: 26 }, (_, i) => i * 30_000))("stays one proposal, with the same id, through the mission (t = %i ms)", (t) => {
    const first = watchOf(feedAt("m_today", 0), DEMO_WORKERS, demoCtx).proposals[0];
    const r = watchOf(feedAt("m_today", t), DEMO_WORKERS, demoCtx);
    expect(r.proposals.map((p) => [p.groupId, p.id])).toEqual([["finance", first.id]]);
  });

  it("the budget of the prefill is the forecast monthly cost of the larger team, and grows with it", () => {
    const p = watchOf(feedAt("m_today", 0), DEMO_WORKERS, demoCtx).proposals[0];
    const k = demoCtx.costPerWorker.finance!;
    expect(k).toBeGreaterThan(0);
    expect(p.change.budgetUsd).toBe(Math.ceil(p.change.workers * k));
  });

  it("an approval-bound risk says so: more digital workers do not help", () => {
    const hr = DEMO_MISSION_BY_ID.m_hr;
    const found = [];
    for (let t = 0; t <= hr.durationMs; t += 10_000) {
      for (const p of watchOf(feedAt("m_hr", t), DEMO_WORKERS, demoCtx).proposals) if (p.groupId !== "finance") found.push(p);
    }
    expect(found.length).toBeGreaterThan(0);
    for (const p of found) expect(p.kind).toBe("approval-bound");
  });

  it("before the supplier batch there is nothing to propose", () => {
    const morning = DEMO_MISSIONS.find((m) => m.id === "m_vaccine")!;
    expect(watchOf(feedAt(morning.id, 60_000), DEMO_WORKERS, demoCtx).proposals).toEqual([]);
  });
});

// ── Live ─────────────────────────────────────────────────────────────────────────────────────────

const NOW = Date.parse("2026-11-08T16:30:00+07:00");
const finWorkers = DEMO_WORKERS.filter((w) => w.department === "finance");
const table = (over: Partial<AssumptionSet> = {}): AssumptionSet => ({
  version: 3, savedAt: "2026-11-08", enteredByRole: "Kế toán trưởng", slaTarget: {}, delayRatePerHourUsd: {}, teamCostUsdPerMonth: {}, setupCostUsdPerWorker: null, ...over,
});
const queued = (n: number): WorkItem[] => Array.from({ length: n }, (_, i) => ({
  id: `r${i}`, groupId: "finance", workerIds: [], status: "queued", createdAt: NOW - 20 * 60_000, startedAt: null, finishedAt: null, waitingSince: null,
}));
const liveFeed = (assumptions: AssumptionSet | null, items = queued(50)): WorkFeed => ({
  mode: "live", asOf: NOW, items, historyFrom: null, assumptions,
  missing: new Set(["waitData", ...(assumptions ? [] : ["slaTargets", "delayRates", "teamCost", "setupCost"] as const)]),
});

describe("watchOf, Live", () => {
  it("nothing read yet ⇒ not ready, no proposal", () => {
    expect(watchOf(EMPTY_LIVE_FEED, finWorkers, liveWatchContext(EMPTY_LIVE_FEED, finWorkers))).toMatchObject({ ready: false, proposals: [], quiet: [] });
    const noRuns = { ...liveFeed(null), missing: new Set(FEED_FIELDS) };
    expect(watchOf(noRuns, finWorkers, liveWatchContext(noRuns, finWorkers)).ready).toBe(false);
  });

  it("no SLA target in the table ⇒ no proposal, every department 'no-target' (Chưa có mục tiêu SLA cho khối này)", () => {
    const feed = liveFeed(null);
    const r = watchOf(feed, finWorkers, liveWatchContext(feed, finWorkers));
    expect(r.proposals).toEqual([]);
    expect(r.quiet).toEqual([{ groupId: "finance", status: "no-target" }]);
  });

  it("a target from the table, but the platform has no approval capacity ⇒ N/A, never a guess", () => {
    const feed = liveFeed(table({ slaTarget: { finance: "17:30" } }));
    const ctx = liveWatchContext(feed, finWorkers);
    expect(ctx.sla.inputs.finance).toMatchObject({ q: null, A: null });
    expect(watchOf(feed, finWorkers, ctx)).toMatchObject({ proposals: [], quiet: [{ groupId: "finance", status: "na" }] });
  });

  it("with every input known, a Live proposal is 'assumed' and carries the table version for its label", () => {
    const set = table({ slaTarget: { finance: "17:30" }, teamCostUsdPerMonth: { finance: 1_200 } });
    const feed = liveFeed(set, queued(500));
    const base = liveWatchContext(feed, finWorkers);
    // As if the platform listed decided approvals and no run needed one: q = 0 ⇒ the workers set the throughput.
    const ctx: WatchContext = { ...base, sla: { ...base.sla, inputs: { finance: { ...base.sla.inputs.finance!, c0: 10, q: 0 } } } };
    const r = watchOf(feed, finWorkers, ctx);
    expect(r.proposals).toHaveLength(1);
    expect(r.proposals[0]).toMatchObject({ groupId: "finance", provenance: "assumed", assumptions: set, unit: null });
    // k = the table's month for the department per worker ⇒ the budget is the larger team at that rate.
    const n0 = finWorkers.filter((w) => w.baseState !== "OFFLINE").length;
    expect(r.proposals[0].change.budgetUsd).toBe(Math.ceil((1_200 / n0) * r.proposals[0].change.workers));
  });

  it("a deadline already passed with work left is 'past-deadline'", () => {
    const set = table({ slaTarget: { finance: "08:00" } });
    const feed = liveFeed(set);
    const base = liveWatchContext(feed, finWorkers);
    const ctx: WatchContext = { ...base, sla: { ...base.sla, inputs: { finance: { ...base.sla.inputs.finance!, c0: 10, q: 0 } } } };
    const [p] = watchOf(feed, finWorkers, ctx).proposals;
    expect(p).toMatchObject({ kind: "past-deadline", evidence: { extraWorkers: null } });
    expect(p.change.workers).toBe(finWorkers.filter((w) => w.baseState !== "OFFLINE").length);
  });

  it("no ok run on the roster ⇒ capacity per worker N/A, not 0 tasks an hour", () => {
    const idle = finWorkers.map((w) => ({ ...w, stats: { ...w.stats, tasksCompleted: 0 } }));
    expect(liveWatchContext(liveFeed(null), idle).sla.inputs.finance?.c0).toBeNull();
  });
});

describe("watchContextOf: the one SLA context (the card and Ask's sla-risk read it)", () => {
  it("Demo: the script's context, built once per roster", () => {
    const feed = feedAt("m_today", 0);
    const a = watchContextOf(feed, DEMO_WORKERS);
    expect(a).toEqual(demoWatchContext(DEMO_WORKERS));
    expect(watchContextOf(feed, DEMO_WORKERS)).toBe(a);
    const fewer = DEMO_WORKERS.slice(1);
    expect(watchContextOf(feed, fewer)).not.toBe(a);
    expect(watchContextOf(feed, fewer)).toEqual(demoWatchContext(fewer));
  });

  it("Live: the roster and the assumption table, never the script", () => {
    const set = table({ slaTarget: { finance: "17:30" }, teamCostUsdPerMonth: { finance: 1_200 } });
    const feed = liveFeed(set);
    const ctx = watchContextOf(feed, finWorkers);
    expect(ctx).toEqual(liveWatchContext(feed, finWorkers));
    expect(ctx).toMatchObject({ sla: { mode: "live" }, scriptedTargets: {}, units: {} });
  });
});

describe("deciding a proposal stays in this browser (R-27)", () => {
  afterEach(() => vi.restoreAllMocks());

  it("accept and dismiss record the choice in the session; no request is made", () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(() => Promise.reject(new Error("no network in this test")));
    const st = useStore.getState();
    st.openProposal("sla:finance:1");
    st.openProposal("sla:hr:1");
    st.decideProposal("sla:finance:1", "accepted");
    st.decideProposal("sla:hr:1", "declined");
    expect(useStore.getState().proposals).toEqual(expect.arrayContaining([{ id: "sla:finance:1", status: "accepted" }, { id: "sla:hr:1", status: "declined" }]));
    expect(fetchSpy).not.toHaveBeenCalled();
  });
});
