/**
 * The forecast's inputs (spec R-25, R-26, R-32): Demo's Accounting scenario reads the same numbers as the
 * coordinator's proposal (engine/watch.ts), so the proposal's "Thử nếu như" meets the deadline it was made for;
 * Live never invents an input (N/A), takes the SLA target, setup cost and team cost only from the table
 * ("assumed"), and an estimate from totals is "estimated".
 */
// @vitest-environment node
import { describe, expect, it } from "vitest";
import type { Actor, AssumptionSet, WorkFeed } from "@/domain/types";
import { CAPACITY_MAX, forecastTeam, MAX_WORKERS_FACTOR } from "@/domain/forecast";
import { projectMission } from "@/engine/projection";
import { EMPTY_LIVE_FEED } from "@/engine/feed";
import { demoWatchContext, watchOf } from "@/engine/watch";
import type { LiveSummary } from "@/engine/store";
import { demoFeedAt } from "@/demo/feed";
import { DEMO_MISSION_BY_ID } from "@/demo/missions";
import { DEMO_WORKERS } from "@/demo/workers";
import { DEMO_HUMANS } from "@/demo/humans";
import { onlineWorkersOf } from "@/demo/backlog";
import { forecastContextOf, forecastGroups, inputProvenance } from "./base";
import { assumptionRows, limitsOf, slaOutlook, startChange } from "./model";

const actors: Actor[] = [...DEMO_WORKERS, ...DEMO_HUMANS];
const feedAt = (missionId: string, tMs: number): WorkFeed => demoFeedAt(projectMission(DEMO_MISSION_BY_ID[missionId], actors, tMs, { ambient: true }));
const demo = (tMs = 0) => forecastContextOf("finance", { feed: feedAt("m_today", tMs), workers: DEMO_WORKERS, summary: null, wallNow: 0 });

const TABLE: AssumptionSet = {
  version: 3, savedAt: "2026-11-08", enteredByRole: "Giám đốc Tài chính",
  slaTarget: { finance: "17:00" }, delayRatePerHourUsd: {}, teamCostUsdPerMonth: { finance: 600 }, setupCostUsdPerWorker: 900,
};
const SUMMARY: LiveSummary = { window: { from: "2026-10-09", to: "2026-11-07" }, costUsd: 300, inputTokens: 0, outputTokens: 0, hoursSaved: null, valueUsd: 1500, netValueUsd: null, roiRatio: null };
const live = (feed: Partial<WorkFeed> = {}, summary: LiveSummary | null = null) =>
  forecastContextOf("finance", { feed: { ...EMPTY_LIVE_FEED, ...feed }, workers: DEMO_WORKERS, summary, wallNow: Date.parse("2026-11-08T15:00:00+07:00") });

describe("Demo: Accounting's 2 000 invoices", () => {
  it("reads the scripted invoice numbers and the signals, the same the proposal reads", () => {
    const ctx = demo();
    const n0 = onlineWorkersOf("finance").length;
    expect(ctx.base).toMatchObject({ mode: "demo", n0, c0: 300, lambda: 120, B: 2_000, q: 0.01, A: 30, S: 1_200 });
    expect(ctx.base.v).toBeGreaterThan(0);
    expect(ctx.base.k).toBeCloseTo(demoWatchContext(DEMO_WORKERS).costPerWorker.finance!, 6);
    expect(ctx).toMatchObject({ slaTarget: "17:30", slaProvenance: "simulated", assumptions: null, unit: { vi: "hoá đơn", en: "invoices" } });
    for (const r of assumptionRows(ctx)) if (r.provenance) expect(r.provenance).toBe("simulated");
  });

  it("the proposal's 'Thử nếu như' meets the 17:30 close that today's team misses", () => {
    const feed = feedAt("m_today", 0);
    const p = watchOf(feed, DEMO_WORKERS, demoWatchContext(DEMO_WORKERS)).proposals[0];
    const ctx = demo();
    const f = forecastTeam(ctx.base, p.change);
    expect(slaOutlook(ctx, f.now)).toMatchObject({ status: "late", target: "17:30" });
    expect(slaOutlook(ctx, f.next)).toMatchObject({ status: "on-time", target: "17:30" });
    // T0 = 2 000 / (1 800 − 120) h: the same breach time the proposal shows.
    const late = slaOutlook(ctx, f.now);
    expect(late.status === "late" && late.doneAt).toBeCloseTo(p.evidence.breachAt!, -3);
    expect(f.next.throughputPerHour).toBe(300 * p.change.workers);
    expect(f.overBudget).toBe(false);
  });

  it("starts from the team as it is, with a budget that covers it, inside the What-If limits", () => {
    const ctx = demo();
    const c = startChange(ctx);
    expect(c).toMatchObject({ groupId: "finance", workers: ctx.base.n0, capacity: 1 });
    const cost = forecastTeam(ctx.base, c).now.costUsdPerMonth!;
    expect(c.budgetUsd).toBeGreaterThanOrEqual(cost);
    expect(c.budgetUsd % 100).toBe(0);
    const lim = limitsOf(ctx);
    expect(lim.workersMax).toBe(MAX_WORKERS_FACTOR * ctx.base.n0);
    expect(lim.budgetMax).toBeGreaterThanOrEqual(forecastTeam(ctx.base, { workers: lim.workersMax, capacity: CAPACITY_MAX, budgetUsd: 0 }).next.costUsdPerMonth!);
  });

  it("lists every input, at least four, each with a value and a unit row", () => {
    const rows = assumptionRows(demo());
    expect(rows.length).toBeGreaterThanOrEqual(4);
    expect(rows.filter((r) => r.value !== null).length).toBeGreaterThanOrEqual(4);
    expect(rows.map((r) => r.id)).toEqual(["c0", "lambda", "B", "k", "v", "q", "A", "S", "sla", "H", "h"]);
  });

  it("only departments with a scripted queue can be tried", () => {
    const groups = forecastGroups("demo", DEMO_WORKERS);
    expect(groups).toContain("finance");
    expect(groups).not.toContain("executive");
  });
});

describe("Live: N/A, never a made-up input", () => {
  it("nothing read yet: no arrivals, no backlog, no approval numbers, no cost, no target", () => {
    const ctx = live();
    expect(ctx.base).toMatchObject({ mode: "live", lambda: null, B: null, q: null, A: null, k: null, S: null });
    expect(ctx.slaTarget).toBeNull();
    const f = forecastTeam(ctx.base, startChange(ctx));
    expect(f.now.throughputPerHour).toBeNull();
    expect(f.next.clears).toBeNull();
    expect(f.paysBack).toBeNull();
    expect(f.addedValueUsdPerMonth).toBeNull();
    expect(slaOutlook(ctx, f.next)).toEqual({ status: "no-target" });
  });

  it("the table fills the SLA target, the setup cost and the team cost, and every result using them is 'assumed'", () => {
    const ctx = live({ assumptions: TABLE });
    const n0 = ctx.base.n0;
    expect(ctx.base.k).toBeCloseTo(600 / n0, 9);
    expect(ctx.base.S).toBe(900);
    expect(ctx).toMatchObject({ slaTarget: "17:00", slaProvenance: "assumed", assumptions: TABLE });
    expect(inputProvenance(ctx.base, "k")).toBe("assumed");
    expect(inputProvenance(ctx.base, "S")).toBe("assumed");
    const f = forecastTeam(ctx.base, { workers: n0 + 1, capacity: 1, budgetUsd: 0 });
    expect(f.provenance.cost).toBe("assumed");
    expect(f.provenance.payback).toBe("assumed");
    expect(f.now.costUsdPerMonth).toBeCloseTo(600, 6);
    // q and A are not on the platform: throughput, and so the SLA, stay N/A even with a target.
    expect(slaOutlook(ctx, f.next)).toEqual({ status: "na", target: "17:00" });
  });

  it("without a team cost in the table, the summary's cost is shared per worker and marked an estimate", () => {
    const ctx = live({}, SUMMARY);
    expect(ctx.base.k).toBeGreaterThan(0);
    expect(inputProvenance(ctx.base, "k")).toBe("estimated");
    expect(inputProvenance(ctx.base, "v")).toBe("estimated");
    expect(ctx.base.v).toBeGreaterThan(0);
    expect(forecastTeam(ctx.base, startChange(ctx)).provenance.cost).toBe("estimated");
  });

  it("c0 comes from the roster's ok runs, a 30-day average and so an estimate; none ⇒ N/A, never 0 an hour", () => {
    expect(live().base.c0).toBeGreaterThan(0);
    expect(inputProvenance(live().base, "c0")).toBe("estimated");
    const idle = DEMO_WORKERS.map((w) => ({ ...w, stats: { ...w.stats, tasksCompleted: 0 } }));
    expect(forecastContextOf("finance", { feed: EMPTY_LIVE_FEED, workers: idle, summary: null, wallNow: 0 }).base.c0).toBeNull();
  });
});
