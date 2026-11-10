/**
 * Every encounter is a conversation about a step: it must start while that step is still live for
 * both people in it. The sender hands work over for a step the receiver is on (or about to be on),
 * so the talk may never begin after the receiver's step has already ended; and it never begins
 * before the handoff exists in the script. Reported from the BHXH mission by the previous scene
 * slice: one call started after the recipient's step had finished.
 */
import { describe, expect, it } from "vitest";
import { DEMO_MISSIONS } from "@/demo/missions";
import { DEMO_WORKERS } from "@/demo/workers";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEPARTMENTS } from "@/demo/departments";
import { computeEncounters, type Encounter } from "./encounters";

const ACTORS = [...DEMO_WORKERS, ...DEMO_HUMANS];
const schedules = DEMO_MISSIONS.map((m) => ({ m, s: computeEncounters(m, ACTORS, DEPARTMENTS) }));

/** When the talk starts: on arrival for a walk or a meeting, at once for a call or a word from the desk. */
const talkStart = (e: Encounter) => (e.kind === "walk" || e.kind === "meet" ? e.tArrive : e.t0);

describe.each(schedules.map(({ m, s }) => [m.id, m, s] as const))("encounter sequence of %s", (_id, mission, schedule) => {
  const stepOwner = new Map(mission.steps.map((st) => [st.id, st.workerId]));
  /** [start, end] of each step's life, by step id; a step never started runs from its first event to the end. */
  const life = new Map<string, { a: number; b: number }>();
  for (const e of mission.events) {
    if (e.type === "step.started" && !life.has(e.stepId)) life.set(e.stepId, { a: e.t, b: mission.durationMs });
    if (e.type === "step.completed" || e.type === "step.failed") { const l = life.get(e.stepId); if (l) l.b = e.t; }
  }
  const handoffs = mission.events.filter((e) => e.type === "handoff");

  it("starts every encounter before the receiver's step has ended", () => {
    const late: string[] = [];
    for (const e of schedule.encounters) {
      const l = life.get(e.stepId);
      // A delivery (the sender's own finished step carried to a person) has no receiving step to be late for.
      if (!l || stepOwner.get(e.stepId) !== e.to) continue;
      if (talkStart(e) >= l.b) late.push(`${e.kind} ${e.from}>${e.to} for ${e.stepId}: starts at ${Math.round(talkStart(e))} but the step ended at ${l.b}`);
    }
    expect(late).toEqual([]);
  });

  it("never starts an encounter before its handoff exists, nor after the mission ends", () => {
    for (const e of schedule.encounters) {
      const h = handoffs.find((x) => x.type === "handoff" && x.stepId === e.stepId && x.from === e.from && x.to === e.to);
      if (!h) throw new Error(`no handoff for ${e.from}>${e.to}#${e.stepId}`);
      expect(e.t0, `${e.kind} ${e.from}>${e.to}`).toBeGreaterThanOrEqual(h.t - 1);
      expect(talkStart(e), `${e.kind} ${e.from}>${e.to}`).toBeLessThanOrEqual(mission.durationMs);
    }
  });

  it("keeps the sender on it too: a sender's own next step has not begun when they start talking", () => {
    for (const e of schedule.encounters) {
      // The step the sender starts next, after this handoff, must wait for the talk to begin.
      const next = mission.events.find((x) => x.type === "step.started" && x.t > e.t0 && stepOwner.get(x.stepId) === e.from && x.stepId !== e.stepId);
      if (next && next.type === "step.started") expect(talkStart(e), `${e.kind} ${e.from}>${e.to} vs ${next.stepId}`).toBeLessThanOrEqual(next.t + 1);
    }
  });
});
