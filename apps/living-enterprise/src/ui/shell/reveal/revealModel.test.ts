/**
 * Evidence, approvers and the failure point, derived from the real scripted missions through the
 * real projection: nothing here is counted by hand.
 */
import { describe, expect, it } from "vitest";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEMO_MISSIONS } from "@/demo/missions";
import { DEMO_WORKERS } from "@/demo/workers";
import { projectMission } from "@/engine/projection";
import { t } from "@/i18n";
import { missionRunMs } from "../missionStatus";
import { approversOf, evidenceOf, failurePointOf } from "./revealModel";

const ACTORS = [...DEMO_WORKERS, ...DEMO_HUMANS];
const atEnd = (m: (typeof DEMO_MISSIONS)[number]) => projectMission(m, ACTORS, m.durationMs);

const successful = DEMO_MISSIONS.filter((m) => { const s = atEnd(m); return s.failedSteps === 0 && s.completedSteps === m.steps.length; });
const stopped = DEMO_MISSIONS.filter((m) => atEnd(m).failedSteps > 0);

describe("evidenceOf", () => {
  it("has one card per step that ran, in order, with the step's outputs, tokens and a duration", () => {
    expect(successful.length).toBeGreaterThan(0);
    for (const m of successful) {
      const snap = atEnd(m);
      const cards = evidenceOf(m, snap, DEMO_WORKERS, DEMO_HUMANS);
      expect(cards.map((c) => c.stepId)).toEqual(m.steps.map((s) => s.id));
      cards.forEach((c, i) => {
        expect(c.index).toBe(i);
        expect(c.status).toBe("succeeded");
        expect(c.workerId).toBe(m.steps[i].workerId);
        expect(c.outputs).toEqual(snap.steps[c.stepId].outputs);
        expect(c.durationMs).not.toBeNull();
        expect(c.durationMs!).toBeGreaterThanOrEqual(0);
      });
    }
  });

  it("stops at the failure: steps that never started leave no card, the failed one carries its error", () => {
    expect(stopped.length).toBeGreaterThan(0);
    for (const m of stopped) {
      const snap = atEnd(m);
      const cards = evidenceOf(m, snap, DEMO_WORKERS, DEMO_HUMANS);
      expect(cards.length).toBeLessThan(m.steps.length);
      const failed = cards.find((c) => c.status === "failed")!;
      expect(failed).toBeTruthy();
      expect(failed.error).toBeTruthy();
      expect(cards.some((c) => c.status === "pending")).toBe(false);
    }
  });

  it("mid-run, a running step is a card without a duration", () => {
    const m = DEMO_MISSIONS[0];
    const firstStart = m.events.find((e) => e.type === "step.started")!.t;
    const snap = projectMission(m, ACTORS, firstStart + 1);
    const cards = evidenceOf(m, snap, DEMO_WORKERS, DEMO_HUMANS);
    expect(cards).toHaveLength(1);
    expect(cards[0].status).toBe("running");
    expect(cards[0].durationMs).toBeNull();
  });
});

describe("approversOf", () => {
  it("names each person who approved, by role, once", () => {
    const withGate = DEMO_MISSIONS.find((m) => m.events.some((e) => e.type === "approval.decided"))!;
    const snap = atEnd(withGate);
    const names = approversOf(withGate, snap, DEMO_WORKERS, DEMO_HUMANS);
    expect(names.length).toBeGreaterThan(0);
    expect(new Set(names).size).toBe(names.length);
    const requested = withGate.events.find((e) => e.type === "approval.requested")!;
    if ("approverId" in requested && requested.approverId) {
      const human = DEMO_HUMANS.find((h) => h.id === requested.approverId)!;
      expect(names).toContain(t(human.role));
    }
    for (const n of names) expect(n.startsWith("h_")).toBe(false);
  });

  it("is empty before any decision", () => {
    const m = DEMO_MISSIONS[0];
    expect(approversOf(m, projectMission(m, ACTORS, 0), DEMO_WORKERS, DEMO_HUMANS)).toEqual([]);
  });
});

describe("failurePointOf", () => {
  it("names the failed step with its index and error", () => {
    for (const m of stopped) {
      const f = failurePointOf(m, atEnd(m))!;
      expect(f).toBeTruthy();
      expect(m.steps[f.index].id).toBe(f.step.id);
      expect(f.error).toBeTruthy();
    }
  });

  it("is null when every step succeeded", () => {
    for (const m of successful) expect(failurePointOf(m, atEnd(m))).toBeNull();
  });
});

describe("one duration for a whole run (review of the film: 9m55, 11m 2s and 12m30 for one mission)", () => {
  it("a run lasts from start to mission.completed, not the script's tail", () => {
    for (const m of DEMO_MISSIONS) {
      const last = m.events[m.events.length - 1];
      expect(missionRunMs(m), m.id).toBe(last.type === "mission.completed" ? last.t : m.durationMs);
      expect(missionRunMs(m), m.id).toBeLessThanOrEqual(m.durationMs);
    }
  });
});
