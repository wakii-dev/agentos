/**
 * Answers in Live Mode (R-19, R-28, R-32): nothing read ⇒ every answer is N/A and shows no number; a field the
 * platform did not return ⇒ that answer is N/A; real counts are counted; an input from the assumption table
 * ⇒ provenance "assumed" and the "Bảng giả định bản n, ngày" source; it is never "measured".
 */
import { describe, expect, it } from "vitest";
import type { AssumptionSet, FeedField, WorkFeed, WorkItem } from "@/domain/types";
import { applyAssumptions } from "@/domain/assumptions";
import { vnDayStartMs } from "@/domain/economics";
import { EMPTY_LIVE_FEED } from "@/engine/feed";
import type { LiveSummary } from "@/engine/store";
import { DEPARTMENTS } from "@/demo/departments";
import { DEMO_WORKERS } from "@/demo/workers";
import { ASK_INTENTS } from "./catalog";
import { answerQuestion, sampleQuestion } from "./answer";
import type { AskContext } from "./types";

const NOW = Date.parse("2026-11-08T09:30:00+07:00");
const MIN = 60_000;
const roster = DEMO_WORKERS.filter((w) => w.department === "finance" || w.department === "it_ops");
const fin = roster.find((w) => w.department === "finance")!;
const ctx = (summary: LiveSummary | null = null): AskContext => ({ mission: null, summary, states: {}, humans: [], departments: DEPARTMENTS });
const NOT_ON_PLATFORM: FeedField[] = ["slaTargets", "delayRates", "teamCost", "setupCost", "waitData"];

const item = (id: string, over: Partial<WorkItem>): WorkItem => ({
  id, groupId: "finance", workerIds: [fin.id], status: "done", createdAt: NOW - 60 * MIN, startedAt: NOW - 60 * MIN,
  finishedAt: NOW - 50 * MIN, waitingSince: null, workflowId: "wf_invoice", ...over,
});
function live(items: WorkItem[], missing: FeedField[] = NOT_ON_PLATFORM, historyFrom = vnDayStartMs(NOW) - 60 * MIN): WorkFeed {
  return { mode: "live", asOf: NOW, items, missing: new Set(missing), historyFrom, assumptions: null };
}
const ask = (feed: WorkFeed, intent: (typeof ASK_INTENTS)[number], summary: LiveSummary | null = null) =>
  answerQuestion(sampleQuestion(intent, roster).vi, feed, roster, NOW, ctx(summary));

const SET: AssumptionSet = {
  version: 3, savedAt: "2026-11-07", enteredByRole: "Giám đốc Tài chính",
  slaTarget: { finance: "17:30" }, delayRatePerHourUsd: { finance: 20 }, teamCostUsdPerMonth: {}, setupCostUsdPerWorker: null,
};
const SUMMARY: LiveSummary = {
  window: { from: "2026-10-09", to: "2026-11-08" }, costUsd: 812.5, inputTokens: 1, outputTokens: 1,
  hoursSaved: 64.5, valueUsd: null, netValueUsd: null, roiRatio: null,
};

describe("Live, nothing read yet", () => {
  it.each(ASK_INTENTS)("%s: N/A, no made-up number, provenance measured (never simulated)", (intent) => {
    const a = ask(EMPTY_LIVE_FEED, intent);
    expect(a.kind).toBe(intent);
    expect(a.mode).toBe("live");
    expect(a.provenance).not.toBe("simulated");
    expect(a.provenance).not.toBe("assumed");
    if (intent === "worker-status") {
      expect(a.text.vi).toContain("N/A");
      return;
    }
    expect(a.figure?.vi ?? "N/A").toBe("N/A");
    expect(a.text.vi).toContain("N/A");
    expect(Object.values(a.numbers).every((v) => v === null || v === 0)).toBe(true);
  });
});

describe("Live, read", () => {
  it("done-today counts the runs done since 00:00 Vietnam time; a read that starts after midnight is a minimum", () => {
    const items = [
      item("r1", { finishedAt: NOW - 30 * MIN }), item("r2", { finishedAt: NOW - 5 * MIN }),
      item("r3", { finishedAt: vnDayStartMs(NOW) - MIN }), item("r4", { status: "failed", finishedAt: NOW - MIN }),
    ];
    const a = ask(live(items), "done-today");
    expect(a.numbers.tasks).toBe(2);
    expect(a.figure?.vi).toBe("2");
    expect(a.provenance).toBe("measured");
    const partial = ask(live(items, NOT_ON_PLATFORM, NOW - 120 * MIN), "done-today");
    expect(partial.figure?.vi).toBe("≥ 2");
  });

  it("longest-approval: from /approvals; no role ⇒ \"Người duyệt\"; the camera goes to the work, Live has no people", () => {
    const items = [
      item("a1", { status: "waiting_approval", waitingSince: NOW - 40 * MIN, approverRole: null, finishedAt: null }),
      item("a2", { status: "waiting_approval", waitingSince: NOW - 10 * MIN, approverRole: { vi: "Kế toán trưởng", en: "Chief Accountant" }, finishedAt: null }),
    ];
    const a = ask(live(items), "longest-approval");
    expect(a.numbers.waitMs).toBe(40 * MIN);
    expect(a.text.vi).toContain("Người duyệt");
    expect(a.target).toEqual({ kind: "worker", id: fin.id });
    expect(ask(live(items, [...NOT_ON_PLATFORM, "approvals"]), "longest-approval").text.vi).toContain("N/A");
  });

  it("waiting-cost: no rate in the table ⇒ N/A; a rate ⇒ the number, \"assumed\", sourced to the table version", () => {
    const items = [item("a1", { status: "waiting_approval", waitingSince: NOW - 90 * MIN, finishedAt: null })];
    const bare = ask(live(items), "waiting-cost");
    expect(bare.figure?.vi).toBe("N/A");
    expect(bare.numbers.usd).toBeNull();
    expect(bare.provenance).toBe("measured");
    const a = ask(applyAssumptions(live(items), SET), "waiting-cost");
    expect(a.numbers.usd).toBeCloseTo(1.5 * 20, 9);
    expect(a.provenance).toBe("assumed");
    expect(a.assumption).toEqual({ version: 3, savedAt: "2026-11-07" });
    expect(a.source?.vi).toContain("Bảng giả định bản 3, 2026-11-07");
  });

  it("sla-risk: no target ⇒ says so (N/A); a target from the table ⇒ checked, \"assumed\", N/A without approval capacity", () => {
    const items = [item("q1", { status: "queued", startedAt: null, finishedAt: null })];
    const none = ask(live(items), "sla-risk");
    expect(none.text.vi).toContain("Chưa có mục tiêu SLA");
    expect(none.provenance).toBe("measured");
    const a = ask(applyAssumptions(live(items), SET), "sla-risk");
    expect(a.provenance).toBe("assumed");
    expect(a.text.vi).toContain("N/A");
    expect(a.source?.vi).toContain("Bảng giả định bản 3");
  });

  it("hours-saved and cost: the summary with its window; not read ⇒ N/A; a null value ⇒ N/A", () => {
    const feed = live([], ["slaTargets", "delayRates", "teamCost", "setupCost", "waitData"]);
    const h = ask(feed, "hours-saved", SUMMARY);
    expect(h.numbers.hours).toBe(64.5);
    expect(h.source?.vi).toContain("09/10 → 08/11");
    const c = ask(feed, "cost", SUMMARY);
    expect(c.numbers.totalCostUsd).toBe(812.5);
    expect(c.figure?.vi).toBe("$812,50");
    expect(c.figure?.en).toBe("$812.50");
    expect(ask(feed, "cost", null).figure?.vi).toBe("N/A");
    expect(ask(feed, "hours-saved", { ...SUMMARY, hoursSaved: null }).text.vi).toContain("N/A");
  });

  it("failures: the run that failed; the platform gives no reason ⇒ N/A", () => {
    const a = ask(live([item("f1", { status: "failed", finishedAt: NOW - 3 * MIN })]), "failures");
    expect(a.numbers.count).toBe(1);
    expect(a.text.vi).toContain("N/A, nền tảng chưa trả lý do lỗi");
    expect(a.target).toEqual({ kind: "worker", id: fin.id });
  });

  it("busiest and slow read the runs; runs missing ⇒ N/A", () => {
    const items = [
      item("d1", { startedAt: NOW - 30 * MIN, finishedAt: NOW - 20 * MIN }),
      item("d2", { startedAt: NOW - 25 * MIN, finishedAt: NOW - 15 * MIN }),
      item("r1", { status: "running", startedAt: NOW - 30 * MIN, finishedAt: null }),
    ];
    const slow = ask(live(items), "slow");
    expect(slow.numbers).toEqual({ ratio: 3, elapsedMs: 30 * MIN, medianMs: 10 * MIN });
    expect(slow.text.vi).toContain("gấp 3 lần");
    const busy = ask(live(items), "busiest");
    expect(busy.target).toEqual({ kind: "department", id: "finance" });
    expect(busy.numbers.wip).toBe(1);
    for (const intent of ["slow", "busiest"] as const) expect(ask(live(items, [...NOT_ON_PLATFORM, "runs"]), intent).figure?.vi).toBe("N/A");
  });
});
