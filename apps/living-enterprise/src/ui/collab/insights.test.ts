import { describe, expect, it } from "vitest";
import type { Mission, MissionEvent } from "@/domain/types";
import { eventJump, findBottleneck, findFailure, missionFailed } from "./insights";

const msg = (s: string) => ({ vi: s, en: s });
const mission = (events: MissionEvent[]): Mission => ({
  id: "m", title: msg("m"), prompt: msg("p"), department: "finance", startedAt: "2026-11-06T09:00:00+07:00", durationMs: 1000, events,
  steps: ["a", "b", "c"].map((id) => ({ id, name: msg(id), workerId: `w_${id}`, inputs: [] })),
  estimatedValueUsd: 100, valueSplit: { savings: 1, revenue: 0 }, manualEffortHours: 10, humanEffortHours: 1, infraCostUsd: 1, summary: msg("s"),
});
const ok = (id: string, from: number, to: number): MissionEvent[] => [{ t: from, type: "step.started", stepId: id }, { t: to, type: "step.completed", stepId: id }];
const done: MissionEvent = { t: 999, type: "mission.completed", outcome: msg("o") };

describe("findBottleneck", () => {
  it("names the longest approval wait when it beats the work itself", () => {
    const m = mission([...ok("a", 0, 100), { t: 100, type: "step.started", stepId: "b" }, { t: 120, type: "approval.requested", stepId: "b", title: msg("t"), risk: "high" }, { t: 620, type: "approval.decided", stepId: "b", decision: "approved", by: "x" }, { t: 650, type: "step.completed", stepId: "b" }, ...ok("c", 650, 700), done]);
    expect(findBottleneck(m)).toEqual({ kind: "approval", stepId: "b", workerId: "w_b", startT: 120, durationMs: 500 });
  });
  it("names a step's own work, excluding its waits", () => {
    const m = mission([...ok("a", 0, 100), ...ok("b", 100, 600), ...ok("c", 600, 650), done]);
    expect(findBottleneck(m)).toEqual({ kind: "step", stepId: "b", workerId: "w_b", startT: 100, durationMs: 500 });
    const waited = mission([{ t: 0, type: "step.started", stepId: "a" }, { t: 10, type: "approval.requested", stepId: "a", title: msg("t"), risk: "low" }, { t: 90, type: "approval.decided", stepId: "a", decision: "approved", by: "x" }, { t: 100, type: "step.completed", stepId: "a" }, done]);
    expect(findBottleneck(waited)?.kind).toBe("approval");
    expect(findBottleneck(waited)?.durationMs).toBe(80);
  });
  it("counts a failure before its retry as a delay, and is null with nothing to measure", () => {
    const m = mission([{ t: 0, type: "step.started", stepId: "a" }, { t: 10, type: "step.failed", stepId: "a", error: msg("e") }, { t: 400, type: "step.retried", stepId: "a" }, { t: 420, type: "step.completed", stepId: "a" }, done]);
    expect(findBottleneck(m)).toMatchObject({ kind: "retry", durationMs: 390 });
    expect(findBottleneck(mission([done]))).toBeNull();
  });
});

describe("findFailure", () => {
  it("is null when every failure recovered", () => {
    const m = mission([{ t: 0, type: "step.started", stepId: "a" }, { t: 10, type: "step.failed", stepId: "a", error: msg("e") }, { t: 20, type: "step.retried", stepId: "a" }, { t: 30, type: "step.completed", stepId: "a" }, done]);
    expect(findFailure(m)).toBeNull();
    expect(missionFailed(m)).toBe(false);
  });
  it("names the failing step, its worker, the error and what stayed pending", () => {
    const m = mission([...ok("a", 0, 100), { t: 100, type: "step.started", stepId: "b" }, { t: 150, type: "step.failed", stepId: "b", error: msg("boom") }, done]);
    expect(findFailure(m)).toEqual({ stepId: "b", workerId: "w_b", at: 150, error: msg("boom"), pending: [{ stepId: "c", workerId: "w_c" }] });
    expect(missionFailed(m)).toBe(true);
  });
});

describe("eventJump", () => {
  const m = mission([{ t: 0, type: "mission.started" }, { t: 100, type: "step.started", stepId: "a" }, { t: 100, type: "tokens", stepId: "a", model: "x", usage: { input: 1, output: 1, cached: 0 }, latencyMs: 1 }, { t: 300, type: "step.completed", stepId: "a" }]);
  it("moves between distinct moments, so shared timestamps cannot trap it", () => {
    expect(eventJump(m, 100, 1)).toBe(300);
    expect(eventJump(m, 300, -1)).toBe(100);
    expect(eventJump(m, 100, -1)).toBe(0);
    expect(eventJump(m, 200, -1)).toBe(100);
  });
  it("stops at the ends", () => {
    expect(eventJump(m, 0, -1)).toBeNull();
    expect(eventJump(m, 300, 1)).toBeNull();
  });
});
