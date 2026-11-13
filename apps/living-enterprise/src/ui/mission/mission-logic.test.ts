import { describe, expect, it } from "vitest";
import { DEMO_MISSIONS } from "@/demo/missions";
import { DEMO_WORKERS } from "@/demo/workers";
import { missionEconomy } from "@/domain/economics";
import type { Mission, MissionEvent } from "@/domain/types";
import { projectMission } from "@/engine/projection";
import { revealedSteps } from "./planReveal";
import { matchScenario, normalizeText } from "./scenarioMatch";
import { traceMetric } from "./trace";

const [first, second] = DEMO_MISSIONS;
const finalOf = (m: Mission) => projectMission(m, DEMO_WORKERS, m.durationMs);

describe("matchScenario", () => {
  it("strips diacritics and case", () => {
    expect(normalizeText("Đối Soát HOÁ đơn")).toBe("doi soat hoa don");
  });
  it("recognises a template word for word", () => {
    expect(matchScenario(second.prompt.vi, DEMO_MISSIONS, first)).toMatchObject({ kind: "template", mission: { id: second.id } });
    expect(matchScenario(second.prompt.en, DEMO_MISSIONS, first).kind).toBe("template");
  });
  it("maps free text by shared keywords and reports them, with or without diacritics", () => {
    const word = normalizeText(second.title.vi).split(" ").filter((w) => w.length >= 4)[0];
    const r = matchScenario(`vui long xu ly ${word} giup toi`, DEMO_MISSIONS, first);
    expect(r.kind).toBe("keywords");
    expect(r.words).toContain(word);
  });
  it("admits it found nothing and stays on the current scenario", () => {
    expect(matchScenario("xyzzy qwerty", DEMO_MISSIONS, second)).toEqual({ mission: second, kind: "none", words: [] });
    expect(matchScenario("   ", DEMO_MISSIONS, first).kind).toBe("none");
  });
});

describe("revealedSteps", () => {
  it("grows while the first step runs, then stays whole, as a pure function of time", () => {
    const m = first;
    const planned = m.events.find((e) => e.type === "step.completed")?.t ?? m.durationMs;
    expect(revealedSteps(m, 0)).toBe(1);
    expect(revealedSteps(m, planned / 2)).toBeGreaterThan(1);
    expect(revealedSteps(m, planned / 2)).toBeLessThan(m.steps.length);
    expect(revealedSteps(m, planned)).toBe(m.steps.length);
    expect(revealedSteps(m, m.durationMs)).toBe(m.steps.length);
    expect(revealedSteps({ ...m, steps: [] }, 10)).toBe(0);
  });
});

describe("traceMetric reconciles with the tile, for every mission", () => {
  for (const m of DEMO_MISSIONS) {
    it(m.id, () => {
      const snap = finalOf(m);
      const econ = missionEconomy(m, snap);
      const tokens = traceMetric("tokens", m, snap);
      expect(tokens.total).toBe(econ.totalTokens);
      expect(tokens.rows.reduce((a, r) => a + (r.tokens ?? 0), 0)).toBe(econ.totalTokens);
      const cost = traceMetric("cost", m, snap);
      expect(cost.rows.reduce((a, r) => a + (r.costUsd ?? 0), 0) + cost.infraCostUsd).toBeCloseTo(econ.totalCostUsd, 8);
      expect(cost.total).toBeCloseTo(econ.totalCostUsd, 8);
      const value = traceMetric("value", m, snap);
      // The owner's rule: no value unless every step succeeded.
      const expected = snap.failedSteps > 0 ? 0 : econ.valueUsd;
      expect(value.total).toBeCloseTo(expected, 8);
      if (value.rows.length) expect(value.rows.reduce((a, r) => a + (r.valueUsd ?? 0), 0)).toBeCloseTo(expected, 8);
      const hours = traceMetric("hours", m, snap);
      if (snap.failedSteps === 0) expect(hours.manualHours - hours.humanHours).toBeCloseTo(hours.total, 8);
    });
  }
  it("a run cut short traces only the events that have passed", () => {
    const m = first;
    const firstTokens = m.events.find((e) => e.type === "tokens") as Extract<MissionEvent, { type: "tokens" }>;
    const early = projectMission(m, DEMO_WORKERS, firstTokens.t);
    expect(traceMetric("tokens", m, early).rows).toHaveLength(1);
    expect(traceMetric("value", m, early).rows).toHaveLength(0);
  });
  it("a failed mission traces no value and no hours saved", () => {
    const m: Mission = { ...first, id: "m_failed", events: [
      { t: 0, type: "mission.started" }, { t: 1, type: "step.started", stepId: first.steps[0].id },
      { t: 2, type: "step.completed", stepId: first.steps[0].id }, { t: 3, type: "step.started", stepId: first.steps[1].id },
      { t: 4, type: "step.failed", stepId: first.steps[1].id, error: { vi: "lỗi", en: "error" } }, { t: 5, type: "mission.completed", outcome: { vi: "thất bại", en: "failed" } },
    ] };
    const snap = projectMission(m, DEMO_WORKERS, 5);
    expect(traceMetric("value", m, snap)).toMatchObject({ rows: [], total: 0 });
    expect(traceMetric("hours", m, snap).total).toBe(0);
  });
});
