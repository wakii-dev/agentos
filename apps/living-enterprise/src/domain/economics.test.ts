import { describe, expect, it } from "vitest";
import { DEMO_MISSIONS, DEMO_MISSION_BY_ID } from "@/demo/missions";
import { DEMO_WORKERS, DEMO_WORKER_BY_ID } from "@/demo/workers";
import { projectMission } from "@/engine/projection";
import {
  approvalCompliance, costPerTask, dailyTotals, DAY_MS, dayCountersAt, dayLoad, humanInterventionRate, impliedRatePerHourUsd,
  missionEconomy, perDay, periodDays, roiPercent, successRate, tasksDoneToday, timeSavedHours, valuePer1kTokens, valuePerTask,
  vnDayStartMs, VN_OFFSET_MS, workerEconomy, workforceKpis,
} from "./economics";
import { tokenCostUsd, totalTokens } from "./pricing";
import type { Worker } from "./types";

/** The one execution that truly fails: its value is asserted separately below. */
const STOPPED = "m_finance";
const llmCostOf = (w: Worker) => (w.kind === "ai" && w.model ? tokenCostUsd(w.model, w.stats.tokens) : 0);

describe("ratios return null (N/A) on zero denominators", () => {
  it("valuePer1kTokens / costPerTask / valuePerTask / roiPercent", () => {
    expect(valuePer1kTokens(100, 0)).toBeNull();
    expect(valuePer1kTokens(100, -5)).toBeNull();
    expect(costPerTask(10, 0)).toBeNull();
    expect(valuePerTask(10, 0)).toBeNull();
    expect(roiPercent(100, 0)).toBeNull();
  });
  it("successRate / humanInterventionRate / approvalCompliance", () => {
    expect(successRate(0, 0)).toBeNull();
    expect(humanInterventionRate(0, 0)).toBeNull();
    expect(approvalCompliance(0, 0)).toBeNull();
  });
  it("…and are plain numbers otherwise", () => {
    expect(valuePer1kTokens(100, 2_000)).toBe(50);
    expect(costPerTask(10, 4)).toBe(2.5);
    expect(valuePerTask(100, 4)).toBe(25);
    expect(roiPercent(300, 100)).toBe(200);
    expect(roiPercent(50, 100)).toBe(-50);
    expect(successRate(9, 1)).toBe(0.9);
    expect(humanInterventionRate(1, 4)).toBe(0.25);
    expect(approvalCompliance(42, 42)).toBe(1);
  });
});

describe("timeSavedHours", () => {
  it("clamps at 0 and otherwise subtracts", () => {
    expect(timeSavedHours(1, 5)).toBe(0);
    expect(timeSavedHours(14, 0.4)).toBeCloseTo(13.6, 10);
    expect(timeSavedHours(0, 0)).toBe(0);
  });
});

describe("workerEconomy", () => {
  it("automation worker: tokens 0, llmCost 0, valuePer1kTokens null, costPerTask defined", () => {
    const w = DEMO_WORKER_BY_ID.w_collector;
    expect(w.kind).toBe("automation");
    const e = workerEconomy(w, 5); // a bogus LLM cost must be ignored for automation
    expect(e.tokens).toEqual({ input: 0, output: 0, cached: 0 });
    expect(e.totalTokens).toBe(0);
    expect(e.llmCostUsd).toBe(0);
    expect(e.valuePer1kTokens).toBeNull();
    const nonLlm = w.stats.infraCostUsd + w.stats.toolCostUsd + w.stats.platformCostUsd;
    expect(e.totalCostUsd).toBeCloseTo(nonLlm, 10);
    expect(e.costPerTask).toBeCloseTo(nonLlm / w.stats.tasksCompleted, 10);
    expect(e.roiPercent).toBeCloseTo(((w.stats.businessValueUsd - nonLlm) / nonLlm) * 100, 8);
    expect(e.provenance).toBe("simulated");
  });

  it("AI worker: an LLM cost is part of the digital salary and value/1K tokens is defined", () => {
    const w = DEMO_WORKER_BY_ID.w_coordinator;
    const llm = 7.25; // the formula stays honest for any tier, even though the demo roster is self-hosted
    const e = workerEconomy(w, llm);
    expect(e.llmCostUsd).toBe(llm);
    expect(e.totalCostUsd).toBeCloseTo(llm + w.stats.infraCostUsd + w.stats.toolCostUsd + w.stats.platformCostUsd, 10);
    expect(e.totalTokens).toBe(totalTokens(w.stats.tokens));
    expect(e.valuePer1kTokens).toBeCloseTo(w.stats.businessValueUsd / (e.totalTokens / 1000), 10);
    const tasks = w.stats.tasksCompleted + w.stats.tasksFailed;
    expect(e.successRate).toBeCloseTo(w.stats.tasksCompleted / tasks, 10);
    expect(e.failureRate).toBeCloseTo(w.stats.tasksFailed / tasks, 10);
    expect(e.approvalCompliance).toBe(1);
  });

  it("every demo AI worker is self-hosted: $0 token bill, real tokens, cost is infrastructure", () => {
    const ai = DEMO_WORKERS.filter((w) => w.kind === "ai");
    expect(ai.length).toBeGreaterThan(0);
    for (const w of ai) {
      const e = workerEconomy(w, llmCostOf(w));
      expect(e.llmCostUsd, w.name).toBe(0);
      expect(e.totalTokens, w.name).toBeGreaterThan(0);
      expect(e.valuePer1kTokens, w.name).not.toBeNull();
      expect(e.infraCostUsd, w.name).toBeGreaterThan(0);
      expect(e.totalCostUsd, w.name).toBeCloseTo(w.stats.infraCostUsd + w.stats.toolCostUsd + w.stats.platformCostUsd, 10);
    }
  });
});

describe("missionEconomy", () => {
  for (const m of DEMO_MISSIONS) {
    it(`${m.id}: value is 0 until finished, then split + attributed per worker`, () => {
      const start = missionEconomy(m, projectMission(m, DEMO_WORKERS, 0));
      expect(start.valueUsd).toBe(0);
      expect(start.savingsUsd).toBe(0);
      expect(start.revenueUsd).toBe(0);
      expect(start.roiPercent).toBeNull();
      expect(start.valuePer1kTokens).toBeNull();
      expect(start.costPerTask).toBeNull();
      expect(start.timeSavedHours).toBe(0);
      expect(start.valueByWorker).toEqual({});
      expect(start.progress).toBe(0);

      const mid = missionEconomy(m, projectMission(m, DEMO_WORKERS, Math.floor(m.durationMs / 2)));
      expect(mid.valueUsd).toBe(0);
      expect(mid.progress).toBeGreaterThan(0);
      expect(mid.progress).toBeLessThan(1);
      expect(mid.infraCostUsd).toBeCloseTo(m.infraCostUsd * mid.progress, 10);
      expect(mid.llmCostUsd).toBe(0);
      expect(mid.tokens.input).toBeGreaterThan(0);

      if (m.id === STOPPED) return;
      const snap = projectMission(m, DEMO_WORKERS, m.durationMs);
      const end = missionEconomy(m, snap);
      expect(snap.status).toBe("finished");
      expect(end.valueUsd).toBe(m.estimatedValueUsd);
      expect(end.savingsUsd + end.revenueUsd).toBeCloseTo(end.valueUsd, 9);
      expect(end.progress).toBe(1);
      expect(end.infraCostUsd).toBe(m.infraCostUsd);
      expect(end.totalCostUsd).toBeCloseTo(snap.llmCostUsd + m.infraCostUsd, 10);
      expect(end.timeSavedHours).toBeCloseTo(m.manualEffortHours - m.humanEffortHours, 10);
      expect(end.roiPercent).not.toBeNull();
      expect(end.valuePer1kTokens).not.toBeNull();
      const attributed = Object.values(end.valueByWorker).reduce((a, b) => a + b, 0);
      expect(Math.abs(attributed - end.valueUsd)).toBeLessThan(1e-6);
      for (const id of Object.keys(end.valueByWorker)) expect(m.steps.some((s) => s.workerId === id)).toBe(true);
      expect(end.provenance).toBe("simulated");
    });
  }

  describe("a mission that finished without every step succeeding realises nothing", () => {
    const stopped = DEMO_MISSION_BY_ID[STOPPED];
    const snap = projectMission(stopped, DEMO_WORKERS, stopped.durationMs);
    const econ = missionEconomy(stopped, snap);

    it("is the case under test: finished, one step failed, one never ran", () => {
      expect(snap.status).toBe("finished");
      expect(snap.failedSteps).toBe(1);
      expect(snap.completedSteps).toBe(stopped.steps.length - 2);
    });

    it("shows no value, savings, revenue, hours saved or value per 1K tokens", () => {
      expect(econ.valueUsd).toBe(0);
      expect(econ.savingsUsd).toBe(0);
      expect(econ.revenueUsd).toBe(0);
      expect(econ.timeSavedHours).toBe(0);
      expect(econ.valuePer1kTokens).toBeNull();
      expect(econ.valueByWorker).toEqual({});
    });

    it("still counts the cost of what ran, and not of the step that never started", () => {
      const ranShare = (snap.completedSteps + snap.failedSteps) / stopped.steps.length;
      expect(econ.infraCostUsd).toBeCloseTo(stopped.infraCostUsd * ranShare, 10);
      expect(econ.infraCostUsd).toBeLessThan(stopped.infraCostUsd);
      expect(econ.totalCostUsd).toBeCloseTo(econ.infraCostUsd + econ.llmCostUsd, 10);
      expect(econ.totalCostUsd).toBeGreaterThan(0);
      expect(econ.tokens.input).toBeGreaterThan(0);
    });

    it("reads as a full loss, not as N/A", () => {
      expect(econ.roiPercent).toBe(-100);
    });

    it("the rule is about the steps, not this script: one unfinished step is enough", () => {
      const complete = DEMO_MISSION_BY_ID.m_today;
      const done = projectMission(complete, DEMO_WORKERS, complete.durationMs);
      expect(missionEconomy(complete, done).valueUsd).toBe(complete.estimatedValueUsd);
      const short = missionEconomy(complete, { ...done, completedSteps: done.completedSteps - 1 });
      expect(short.valueUsd).toBe(0);
      expect(short.timeSavedHours).toBe(0);
      expect(short.valuePer1kTokens).toBeNull();
    });
  });
});

describe("workforceKpis", () => {
  const economies = DEMO_WORKERS.map((w) => workerEconomy(w, llmCostOf(w)));

  it("sums tasks, cost, value, tokens and recovers the overall success rate", () => {
    const k = workforceKpis(economies, 5);
    const sum = (f: (w: Worker) => number) => DEMO_WORKERS.reduce((a, w) => a + f(w), 0);
    expect(k.totalWorkers).toBe(DEMO_WORKERS.length);
    expect(k.activeWorkers).toBe(5);
    expect(k.tasksCompleted).toBe(sum((w) => w.stats.tasksCompleted));
    expect(k.businessValueUsd).toBe(sum((w) => w.stats.businessValueUsd));
    expect(k.humanHoursSaved).toBe(sum((w) => w.stats.humanHoursSaved));
    expect(k.totalTokens).toBe(sum((w) => (w.kind === "ai" ? totalTokens(w.stats.tokens) : 0)));
    expect(k.llmCostUsd).toBe(0);
    expect(k.totalCostUsd).toBeCloseTo(economies.reduce((a, e) => a + e.totalCostUsd, 0), 10);
    const failed = sum((w) => w.stats.tasksFailed);
    expect(k.successRate).toBeCloseTo(k.tasksCompleted / (k.tasksCompleted + failed), 10);
    expect(k.costPerTask).toBeCloseTo(k.totalCostUsd / k.tasksCompleted, 10);
    expect(k.roiPercent).toBeCloseTo(((k.businessValueUsd - k.totalCostUsd) / k.totalCostUsd) * 100, 8);
    expect(k.provenance).toBe("simulated");
  });

  it("empty workforce yields nulls, not NaN", () => {
    const k = workforceKpis([], 0);
    expect(k.costPerTask).toBeNull();
    expect(k.valuePer1kTokens).toBeNull();
    expect(k.successRate).toBeNull();
    expect(k.roiPercent).toBeNull();
    expect(k.totalWorkers).toBe(0);
  });
});

// ── Round 3: daily averages and the day curve (spec R-20) ──────────────────────────────────────────

describe("periodDays / perDay", () => {
  it.each([
    ["October, both ends included", { from: "2026-10-01", to: "2026-10-31" }, 31],
    ["one day", { from: "2026-11-08", to: "2026-11-08" }, 1],
    ["ISO with a time keeps the day", { from: "2026-10-07T10:00:00Z", to: "2026-11-06T01:00:00Z" }, 31],
    ["to before from ⇒ null", { from: "2026-10-31", to: "2026-10-01" }, null],
    ["unreadable ⇒ null", { from: "soon", to: "2026-10-01" }, null],
  ] as const)("%s", (_, period, want) => {
    expect(periodDays(period)).toBe(want);
  });
  it("perDay = x / days; no days ⇒ null", () => {
    expect(perDay(310, 31)).toBe(10);
    expect(perDay(0, 31)).toBe(0);
    expect(perDay(310, 0)).toBeNull();
    expect(perDay(310, -1)).toBeNull();
    expect(perDay(310, null)).toBeNull();
    expect(perDay(Number.NaN, 31)).toBeNull();
  });
});

describe("impliedRatePerHourUsd = Σ savings / Σ hours saved", () => {
  it("over every mission; no hours ⇒ null", () => {
    expect(impliedRatePerHourUsd([{ savingsUsd: 300, timeSavedHours: 10 }, { savingsUsd: 100, timeSavedHours: 10 }])).toBe(20);
    expect(impliedRatePerHourUsd([{ savingsUsd: 300, timeSavedHours: 0 }])).toBeNull();
    expect(impliedRatePerHourUsd([])).toBeNull();
  });
});

describe("dayLoad L(τ): 08–12 → 0..0.45 · 12–13 → 0.45..0.50 · 13–18 → 0.50..1", () => {
  it.each([[0, 0], [8, 0], [10, 0.225], [12, 0.45], [12.5, 0.475], [13, 0.5], [15.5, 0.75], [18, 1], [23, 1], [Number.NaN, 0]])("L(%s) = %s", (h, want) => {
    expect(dayLoad(h)).toBeCloseTo(want, 12);
  });
  it("never decreases over the day", () => {
    let prev = -1;
    for (let h = 0; h <= 24; h += 0.05) {
      const l = dayLoad(h);
      expect(l).toBeGreaterThanOrEqual(prev);
      prev = l;
    }
  });
});

describe("dailyTotals / dayCountersAt", () => {
  const oct = { from: "2026-10-01", to: "2026-10-31" };
  it("Σ_w perDay over each worker's own period", () => {
    const d = dailyTotals([
      { period: oct, tasksCompleted: 310, humanHoursSaved: 62 },
      { period: { from: "2026-11-01", to: "2026-11-10" }, tasksCompleted: 50, humanHoursSaved: 5 },
    ]);
    expect(d.tasks).toBeCloseTo(10 + 5, 12);
    expect(d.hours).toBeCloseTo(2 + 0.5, 12);
    expect(dailyTotals([{ period: { from: "x", to: "y" }, tasksCompleted: 1, humanHoursSaved: 1 }])).toEqual({ tasks: null, hours: null });
    expect(dailyTotals([])).toEqual({ tasks: 0, hours: 0 });
  });
  it("counters = totals × L(τ); usd = hours × rate; no rate ⇒ usd N/A", () => {
    expect(dayCountersAt({ tasks: 100, hours: 20 }, 15, 13)).toEqual({ tasks: 50, hours: 10, usd: 150 });
    expect(dayCountersAt({ tasks: 100, hours: 20 }, null, 18)).toEqual({ tasks: 100, hours: 20, usd: null });
    expect(dayCountersAt({ tasks: null, hours: null }, 15, 18)).toEqual({ tasks: null, hours: null, usd: null });
  });
  it("demo roster: never decreasing, and at 18:00 exactly the daily totals (missions are not added on top)", () => {
    const daily = dailyTotals(DEMO_WORKERS.map((w) => w.stats));
    const finished = DEMO_MISSIONS.filter((m) => m.id !== STOPPED).map((m) => missionEconomy(m, projectMission(m, DEMO_WORKERS, m.durationMs)));
    const rate = impliedRatePerHourUsd(finished);
    expect(rate).not.toBeNull();
    let prev = { tasks: -1, hours: -1, usd: -1 };
    for (let h = 8; h <= 18; h += 0.25) {
      const c = dayCountersAt(daily, rate, h);
      expect(c.tasks as number).toBeGreaterThanOrEqual(prev.tasks);
      expect(c.hours as number).toBeGreaterThanOrEqual(prev.hours);
      expect(c.usd as number).toBeGreaterThanOrEqual(prev.usd);
      prev = c as typeof prev;
    }
    expect(prev).toEqual({ tasks: daily.tasks, hours: daily.hours, usd: (daily.hours as number) * (rate as number) });
  });
});

describe("Live R-20: vnDayStartMs / tasksDoneToday", () => {
  const at = Date.UTC(2026, 10, 9, 6, 0); // 13:00 in Vietnam
  const start = Date.UTC(2026, 10, 8, 17, 0); // 00:00 of the 9th in Vietnam
  it("00:00 Vietnam time (UTC+7) of the day", () => {
    expect(vnDayStartMs(at)).toBe(start);
    expect(vnDayStartMs(start)).toBe(start);
    expect(vnDayStartMs(start - 1)).toBe(start - DAY_MS);
    expect(VN_OFFSET_MS).toBe(7 * 3_600_000);
  });
  it("counts done items finished in [00:00, at]; failed, yesterday's, later and unknown ones are not counted", () => {
    const items = [
      { status: "done" as const, finishedAt: start },
      { status: "done" as const, finishedAt: at },
      { status: "done" as const, finishedAt: start - 1 },
      { status: "done" as const, finishedAt: at + 1 },
      { status: "failed" as const, finishedAt: at - 1 },
      { status: "done" as const, finishedAt: null },
    ];
    expect(tasksDoneToday(items, at)).toBe(2);
    expect(tasksDoneToday([], at)).toBe(0);
  });
});
