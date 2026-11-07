import { describe, expect, it } from "vitest";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEMO_MISSIONS, DEMO_MISSION_BY_ID } from "@/demo/missions";
import { DEMO_WORKERS, DEMO_WORKER_BY_ID } from "@/demo/workers";
import { tokenCostUsd } from "@/domain/pricing";
import type { Mission, MissionSnapshot } from "@/domain/types";
import { COMPLETED_HOLD_MS, LINK_DURATION_MS, eventIndexAt, projectMission, validateMission } from "./projection";

/** Everyone with a state on the floor, as the store projects them. */
const ACTORS = [...DEMO_WORKERS, ...DEMO_HUMANS];
const isHuman = (id: string) => DEMO_HUMANS.some((h) => h.id === id);
/** The one execution that truly fails: everything else must finish with every step succeeded. */
const STOPPED = "m_finance";

/** Deterministic LCG so the "random" sample times are fixed across runs (no Math.random). */
function lcg(seed: number): () => number {
  let s = seed >>> 0;
  return () => { s = (Math.imul(s, 1_664_525) + 1_013_904_223) >>> 0; return s / 2 ** 32; };
}
function sampleTimes(m: Mission, n = 50): number[] {
  const r = lcg(42 + m.id.length);
  return Array.from({ length: n }, () => Math.floor(r() * (m.durationMs + 1)));
}
function sweep(m: Mission, stepMs = 500): number[] {
  const out: number[] = [];
  for (let t = 0; t <= m.durationMs; t += stepMs) out.push(t);
  return out;
}
const snapAt = (m: Mission, t: number): MissionSnapshot => projectMission(m, ACTORS, t);
const workerOf = (m: Mission, stepId: string) => m.steps.find((s) => s.id === stepId)!.workerId;

describe("eventIndexAt", () => {
  const m = DEMO_MISSIONS[0];
  it("is -1 before the first event and inclusive at an exact t", () => {
    expect(eventIndexAt(m.events, -1)).toBe(-1);
    expect(eventIndexAt(m.events, m.events[0].t - 1)).toBe(-1);
    // Several events can share a t (a request opens the moment the mission starts): the LAST one wins.
    const t0 = m.events[0].t;
    expect(eventIndexAt(m.events, t0)).toBe(m.events.filter((e) => e.t <= t0).length - 1);
    expect(eventIndexAt(m.events, m.events[3].t)).toBeGreaterThanOrEqual(3);
    expect(eventIndexAt(m.events, Number.MAX_SAFE_INTEGER)).toBe(m.events.length - 1);
  });
});

describe.each(DEMO_MISSIONS.map((m) => [m.id, m] as const))("projection of %s", (_id, m) => {
  it("passes validateMission", () => {
    expect(() => validateMission(m, ACTORS)).not.toThrow();
  });

  it("t=0 is idle with every worker at its base state", () => {
    const s = snapAt(m, 0);
    expect(s.status).toBe("idle");
    expect(s.eventIndex).toBe(-1);
    expect(s.links).toEqual([]);
    expect(s.completedSteps).toBe(0);
    expect(s.failedSteps).toBe(0);
    expect(s.llmCostUsd).toBe(0);
    expect(s.tokensByWorker).toEqual({});
    expect(s.currentStepId).toBeNull();
    expect(s.pendingApprovalStepId).toBeNull();
    for (const w of ACTORS) expect(s.workerStates[w.id]).toBe(w.baseState);
    for (const st of m.steps) expect(s.steps[st.id].status).toBe("pending");
  });

  it("is deterministic: same t ⇒ deep-equal snapshot, from a fresh (uncached) mission and when scrubbed backwards", () => {
    const times = sampleTimes(m);
    const fresh = structuredClone(m); // a new object ⇒ the memo cache starts empty
    const forward = times.map((t) => snapAt(m, t));
    const again = times.map((t) => projectMission(fresh, ACTORS, t));
    forward.forEach((s, i) => expect(again[i]).toEqual(s));
    const backward = [...times].reverse().map((t) => snapAt(m, t)).reverse();
    forward.forEach((s, i) => expect(backward[i]).toEqual(s));
  });

  it("completedSteps and eventIndex never decrease as t increases", () => {
    let prevDone = -1;
    let prevIdx = -2;
    for (const t of sweep(m, 1_000)) {
      const s = snapAt(m, t);
      expect(s.completedSteps).toBeGreaterThanOrEqual(prevDone);
      expect(s.eventIndex).toBeGreaterThanOrEqual(prevIdx);
      expect(s.tMs).toBe(t);
      prevDone = s.completedSteps;
      prevIdx = s.eventIndex;
    }
  });

  if (m.id !== STOPPED) {
    it("at durationMs the mission is finished and every step succeeded", () => {
      const s = snapAt(m, m.durationMs);
      expect(s.status).toBe("finished");
      expect(s.completedSteps).toBe(m.steps.length);
      expect(s.failedSteps).toBe(0);
      expect(s.currentStepId).toBeNull();
      expect(s.pendingApprovalStepId).toBeNull();
      expect(s.passed).toHaveLength(m.events.length);
      for (const st of m.steps) {
        expect(s.steps[st.id].status).toBe("succeeded");
        expect(s.steps[st.id].finishedAt).toBeGreaterThan(s.steps[st.id].startedAt ?? Infinity * -1);
      }
    });
  }

  it("tokens accrue only to AI workers, with their own model", () => {
    const s = snapAt(m, m.durationMs);
    expect(Object.keys(s.tokensByWorker).length).toBeGreaterThan(0);
    for (const id of Object.keys(s.tokensByWorker)) expect(DEMO_WORKER_BY_ID[id].kind).toBe("ai");
    for (const ev of m.events) {
      if (ev.type !== "tokens") continue;
      const w = DEMO_WORKER_BY_ID[workerOf(m, ev.stepId)];
      expect(w.kind).toBe("ai");
      expect(ev.model).toBe(w.model);
    }
    for (const st of m.steps) {
      const w = DEMO_WORKER_BY_ID[st.workerId];
      if (w.kind === "automation") expect(s.steps[st.id].tokens).toEqual({ input: 0, output: 0, cached: 0 });
    }
  });

  it("llmCostUsd equals the sum over token events via tokenCostUsd (and per-worker costs add up)", () => {
    const s = snapAt(m, m.durationMs);
    const expected = m.events.reduce((a, ev) => a + (ev.type === "tokens" ? tokenCostUsd(ev.model, ev.usage) : 0), 0);
    expect(s.llmCostUsd).toBeCloseTo(expected, 10);
    const perWorker = Object.values(s.llmCostByWorker).reduce((a, b) => a + b, 0);
    expect(perWorker).toBeCloseTo(s.llmCostUsd, 10);
    const perStep = Object.values(s.steps).reduce((a, st) => a + st.llmCostUsd, 0);
    expect(perStep).toBeCloseTo(s.llmCostUsd, 10);
    // Every model is self-hosted (rules P5.1): real token usage, and a token bill of exactly $0.
    expect(m.events.some((ev) => ev.type === "tokens")).toBe(true);
    expect(Object.values(s.tokensByWorker).reduce((a, u) => a + u.input + u.output, 0)).toBeGreaterThan(0);
    expect(s.llmCostUsd).toBe(0);
  });

  it("link progress is within [0,1] and links are only alive for LINK_DURATION_MS", () => {
    for (const t of [...sampleTimes(m), ...sweep(m, 1_000)]) {
      for (const l of snapAt(m, t).links) {
        expect(l.progress).toBeGreaterThanOrEqual(0);
        expect(l.progress).toBeLessThanOrEqual(1);
        const ev = m.events.find((e) => e.type === "handoff" && e.stepId === l.stepId && e.from === l.from && e.to === l.to);
        expect(ev).toBeDefined();
        expect(t).toBeGreaterThanOrEqual(ev!.t);
        expect(t).toBeLessThanOrEqual(ev!.t + LINK_DURATION_MS);
      }
    }
    const h = m.events.find((e) => e.type === "handoff")!;
    expect(snapAt(m, h.t).links.some((l) => l.progress === 0)).toBe(true);
    expect(snapAt(m, h.t + LINK_DURATION_MS).links.some((l) => l.progress === 1)).toBe(true);
    expect(snapAt(m, h.t + LINK_DURATION_MS + 1).links.some((l) => l.stepId === h.stepId)).toBe(false);
  });

  it("a worker is COLLABORATING only while one of its links is alive", () => {
    for (const t of sweep(m, 500)) {
      const s = snapAt(m, t);
      const linked = new Set(s.links.flatMap((l) => [l.from, l.to]));
      for (const [id, st] of Object.entries(s.workerStates)) {
        if (st === "COLLABORATING") expect(linked.has(id)).toBe(true);
      }
    }
  });

  it("the gated step shows WAITING_APPROVAL between request and decision, then resumes", () => {
    const req = m.events.find((e) => e.type === "approval.requested");
    const dec = m.events.find((e) => e.type === "approval.decided");
    expect(req && dec).toBeTruthy();
    if (req?.type !== "approval.requested" || dec?.type !== "approval.decided") throw new Error("unreachable");
    const w = workerOf(m, req.stepId);
    expect(m.steps.find((s) => s.id === req.stepId)?.requiresApproval).toBe(true);
    for (const t of [req.t, req.t + 1_000, Math.floor((req.t + dec.t) / 2), dec.t - 1]) {
      const s = snapAt(m, t);
      expect(s.workerStates[w]).toBe("WAITING_APPROVAL");
      expect(s.pendingApprovalStepId).toBe(req.stepId);
      expect(s.steps[req.stepId].status).toBe("awaiting_approval");
      expect(s.steps[req.stepId].approval?.risk).toBe(req.risk);
      expect(s.steps[req.stepId].approval?.decision).toBeUndefined();
    }
    const after = snapAt(m, dec.t);
    expect(after.workerStates[w]).toBe("WORKING");
    expect(after.pendingApprovalStepId).toBeNull();
    expect(after.steps[req.stepId].status).toBe("running");
    expect(after.steps[req.stepId].approval).toMatchObject({ decision: "approved", by: dec.by, requestedAt: req.t, decidedAt: dec.t, approverId: req.approverId });
    // The human decides: reviewing while the worker waits, free again afterwards.
    expect(snapAt(m, Math.floor((req.t + dec.t) / 2)).workerStates[req.approverId as string]).toBe("WORKING");
    expect(after.workerStates[req.approverId as string]).toBe("IDLE");
  });

  it("w_sentinel stays OFFLINE throughout", () => {
    for (const t of [...sampleTimes(m), 0, m.durationMs]) expect(snapAt(m, t).workerStates.w_sentinel).toBe("OFFLINE");
  });

  it("every handoff involves the worker of its step: the one receiving it, or the one handing back", () => {
    for (const ev of m.events) {
      if (ev.type !== "handoff") continue;
      // Results handed back to a person come from the step's own worker.
      if (isHuman(ev.to)) expect(ev.from).toBe(workerOf(m, ev.stepId));
      else expect(ev.to).toBe(workerOf(m, ev.stepId));
    }
  });
});

describe("the execution that stops", () => {
  const m = DEMO_MISSION_BY_ID[STOPPED];
  const failure = m.events.find((e) => e.type === "step.failed");
  if (failure?.type !== "step.failed") throw new Error("the stopped mission must fail");
  const end = snapAt(m, m.durationMs);

  it("finishes without every step succeeding: one failed, the next never started", () => {
    expect(end.status).toBe("finished");
    expect(end.failedSteps).toBe(1);
    expect(end.completedSteps).toBe(m.steps.length - 2);
    expect(end.steps[failure.stepId].status).toBe("failed");
    expect(end.steps[failure.stepId].error).toEqual(failure.error);
    expect(end.steps[failure.stepId].retries).toBe(0);
    expect(end.steps[failure.stepId].finishedAt).toBeUndefined();
    const last = m.steps[m.steps.length - 1];
    expect(end.steps[last.id].status).toBe("pending");
    expect(end.steps[last.id].startedAt).toBeUndefined();
    expect(end.steps[last.id].tokens).toEqual({ input: 0, output: 0, cached: 0 });
    expect(end.currentStepId).toBeNull();
    expect(end.pendingApprovalStepId).toBeNull();
    expect(end.passed).toHaveLength(m.events.length);
  });

  it("leaves the failing worker FAILED until the end, and it never reads as working again", () => {
    const worker = workerOf(m, failure.stepId);
    for (const t of [failure.t, failure.t + 1_000, m.durationMs]) expect(snapAt(m, t).workerStates[worker]).toBe("FAILED");
  });

  it("replays identically when scrubbed backwards across the failure", () => {
    const forward = [failure.t - 1, failure.t, m.durationMs].map((t) => snapAt(m, t));
    const backward = [m.durationMs, failure.t, failure.t - 1].map((t) => projectMission(structuredClone(m), ACTORS, t)).reverse();
    forward.forEach((snap, i) => expect(backward[i]).toEqual(snap));
    expect(forward[0].steps[failure.stepId].status).toBe("running");
  });
});

describe("mission A specifics", () => {
  const m = DEMO_MISSION_BY_ID.m_incident;

  it("failure then retry on the collector: FAILED → WORKING, retries counted, error cleared", () => {
    const fail = m.events.find((e) => e.type === "step.failed");
    const retry = m.events.find((e) => e.type === "step.retried");
    if (fail?.type !== "step.failed" || retry?.type !== "step.retried") throw new Error("mission A must fail+retry once");
    expect(fail.stepId).toBe(retry.stepId);
    const w = workerOf(m, fail.stepId);
    expect(DEMO_WORKER_BY_ID[w].kind).toBe("automation");
    const during = snapAt(m, fail.t + 1_000);
    expect(during.workerStates[w]).toBe("FAILED");
    expect(during.steps[fail.stepId].status).toBe("failed");
    expect(during.steps[fail.stepId].error).toEqual(fail.error);
    expect(during.failedSteps).toBe(1);
    const after = snapAt(m, retry.t + 1_000);
    expect(after.workerStates[w]).toBe("WORKING");
    expect(after.steps[fail.stepId].status).toBe("running");
    expect(after.steps[fail.stepId].error).toBeUndefined();
    expect(after.steps[fail.stepId].retries).toBe(1);
    expect(after.failedSteps).toBe(0);
    expect(retry.t - fail.t).toBe(20_000);
  });

  it("COMPLETED glow holds, a handoff overlays COLLABORATING, then the worker returns to IDLE", () => {
    const planDone = m.events.find((e) => e.type === "step.completed")!;
    const handoff = m.events.find((e) => e.type === "handoff" && e.t > planDone.t)!;
    const w = workerOf(m, planDone.stepId);
    expect(w).toBe("w_coordinator");
    expect(snapAt(m, planDone.t).workerStates[w]).toBe("COMPLETED");
    expect(snapAt(m, planDone.t + 1_000).workerStates[w]).toBe("COMPLETED");
    expect(snapAt(m, handoff.t + 1_000).workerStates[w]).toBe("COLLABORATING");
    expect(snapAt(m, Math.max(handoff.t + LINK_DURATION_MS, planDone.t + COMPLETED_HOLD_MS) + 1_000).workerStates[w]).toBe("IDLE");
  });

  it("the last worker glows COMPLETED for exactly the hold, then returns to IDLE", () => {
    const last = [...m.events].reverse().find((e) => e.type === "step.completed")!;
    const worker = workerOf(m, last.stepId);
    expect(m.durationMs - last.t).toBeGreaterThan(COMPLETED_HOLD_MS); // tail leaves time to walk back
    expect(snapAt(m, last.t + COMPLETED_HOLD_MS - 1).workerStates[worker]).toBe("COMPLETED");
    expect(snapAt(m, last.t + COMPLETED_HOLD_MS).workerStates[worker]).toBe("IDLE");
    expect(snapAt(m, m.durationMs).workerStates[worker]).toBe("IDLE");
  });
});

describe("validateMission rejects broken scripts", () => {
  const base = DEMO_MISSIONS[0];
  it("unsorted events", () => {
    const m = structuredClone(base);
    [m.events[1], m.events[2]] = [m.events[2], m.events[1]];
    if (m.events[1].t !== m.events[2].t) expect(() => validateMission(m, ACTORS)).toThrow(/not sorted/);
  });
  it("unknown step / worker / model, unpaired approval, missing terminal event", () => {
    const unknownStep = structuredClone(base);
    unknownStep.events.splice(2, 0, { t: unknownStep.events[1].t, type: "output", stepId: "nope", text: { vi: "x", en: "x" } });
    expect(() => validateMission(unknownStep, ACTORS)).toThrow(/unknown step/);

    const unknownWorker = structuredClone(base);
    unknownWorker.steps[0].workerId = "w_ghost";
    expect(() => validateMission(unknownWorker, ACTORS)).toThrow(/unknown worker/);

    const badModel = structuredClone(base);
    const tok = badModel.events.find((e) => e.type === "tokens");
    if (tok?.type === "tokens") tok.model = "gpt-unknown";
    expect(() => validateMission(badModel, ACTORS)).toThrow(/unknown model/);

    const unpaired = structuredClone(base);
    unpaired.events = unpaired.events.filter((e) => e.type !== "approval.requested");
    expect(() => validateMission(unpaired, ACTORS)).toThrow(/without request/);

    const noEnd = structuredClone(base);
    noEnd.events = noEnd.events.filter((e) => e.type !== "mission.completed");
    expect(() => validateMission(noEnd, ACTORS)).toThrow(/mission.completed/);

    const short = structuredClone(base);
    short.durationMs = 1;
    expect(() => validateMission(short, ACTORS)).toThrow(/durationMs/);
  });
});
