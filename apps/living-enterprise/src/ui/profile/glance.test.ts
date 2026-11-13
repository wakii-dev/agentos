import { describe, expect, it } from "vitest";
import type { Mission, MissionSnapshot, StepSnapshot } from "@/domain/types";
import { humanActionsOf, workNowOf } from "./glance";

const m = { vi: "x", en: "x" };
const mission = {
  steps: [
    { id: "a", name: m, workerId: "w1", inputs: [] },
    { id: "b", name: m, workerId: "w2", inputs: ["a"] },
    { id: "c", name: m, workerId: "w3", inputs: ["b"] },
    { id: "d", name: m, workerId: "w2", inputs: ["c"] },
  ],
} as unknown as Mission;

function snap(status: Record<string, StepSnapshot["status"]>, links: { from: string; to: string }[] = [], finishedAt: Record<string, number> = {}): MissionSnapshot {
  const steps = Object.fromEntries(mission.steps.map((s) => [s.id, { status: status[s.id] ?? "pending", finishedAt: finishedAt[s.id] }]));
  return { steps, links, passed: [] } as unknown as MissionSnapshot;
}

describe("workNowOf", () => {
  it("names nothing for a worker who is not in this mission", () => {
    expect(workNowOf(mission, snap({ a: "succeeded" }), "w9")).toEqual({ when: "none", step: null, status: null, partners: [] });
  });
  it("says what a worker finished last, with whom, rather than nothing", () => {
    const now = workNowOf(mission, snap({ a: "succeeded", b: "succeeded", c: "succeeded", d: "succeeded" }, [], { b: 10, d: 90 }), "w2");
    expect(now.when).toBe("last");
    expect(now.step?.id).toBe("d");
    expect(now.partners).toEqual(["w3"]);
    expect(workNowOf(mission, snap({ a: "succeeded" }), "w1").partners).toEqual(["w2"]);
  });
  it("says what is coming up when their step has not started", () => {
    const now = workNowOf(mission, snap({}), "w3");
    expect(now.when).toBe("next");
    expect(now.step?.id).toBe("c");
    expect(now.partners.sort()).toEqual(["w2"]);
  });
  it("finds the worker's busy step and the colleagues around it", () => {
    const now = workNowOf(mission, snap({ a: "succeeded", b: "running" }), "w2");
    expect(now.when).toBe("now");
    expect(now.step?.id).toBe("b");
    expect(now.status).toBe("running");
    expect(now.partners.sort()).toEqual(["w1", "w3"]);
  });
  it("counts a waiting or failed step as what they are on", () => {
    expect(workNowOf(mission, snap({ b: "awaiting_approval" }), "w2").status).toBe("awaiting_approval");
    expect(workNowOf(mission, snap({ b: "failed" }), "w2").status).toBe("failed");
  });
  it("lists an open handoff first, even with no step running", () => {
    const now = workNowOf(mission, snap({ a: "succeeded", b: "running" }, [{ from: "w9", to: "w2" }]), "w2");
    expect(now.partners[0]).toBe("w9");
    expect(workNowOf(mission, snap({}, [{ from: "w1", to: "w3" }]), "w3").partners[0]).toBe("w1");
  });
  it("never lists the worker as their own colleague", () => {
    expect(workNowOf(mission, snap({ d: "running" }), "w2").partners).toEqual(["w3"]);
  });
});

describe("humanActionsOf", () => {
  const title = { vi: "Duyệt", en: "Approve" };
  const label = { vi: "Giao", en: "Hand over" };
  function withApproval(approval: object, passed: object[] = []): MissionSnapshot {
    const s = snap({ b: "awaiting_approval" });
    (s.steps.b as unknown as { approval: object }).approval = approval;
    (s as unknown as { passed: object[] }).passed = passed;
    return s;
  }

  it("lists a decision still waiting on them", () => {
    expect(humanActionsOf(mission, withApproval({ title, risk: "low", approverId: "h1", requestedAt: 5 }), "h1")).toEqual([{ kind: "waiting", t: 5, title }]);
  });
  it("lists what they decided, and what they handed over, newest first", () => {
    const s = withApproval({ title, risk: "low", approverId: "h1", requestedAt: 5, decision: "approved", decidedAt: 9 }, [{ t: 20, type: "handoff", stepId: "a", from: "h1", to: "w1", label }]);
    expect(humanActionsOf(mission, s, "h1")).toEqual([{ kind: "handed", t: 20, to: "w1", label }, { kind: "approved", t: 9, title }]);
  });
  it("ignores other people's decisions and handovers they only received", () => {
    const s = withApproval({ title, risk: "low", approverId: "h2", requestedAt: 5 }, [{ t: 20, type: "handoff", stepId: "a", from: "w1", to: "h1", label }]);
    expect(humanActionsOf(mission, s, "h1")).toEqual([]);
  });
});
