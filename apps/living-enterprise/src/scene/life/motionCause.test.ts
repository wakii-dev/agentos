// @vitest-environment node
import { describe, expect, it } from "vitest";
import { DEMO_MISSIONS } from "@/demo/missions";
import { DEMO_WORKERS } from "@/demo/workers";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEPARTMENTS } from "@/demo/departments";
import { DEMO_LOBBY_STAFF, lobbyVisitsOf } from "@/demo/lobby";
import { demoFeedAt } from "@/demo/feed";
import { projectMission } from "@/engine/projection";
import { computeEncounters } from "../encounters";
import { motionCause, type Motion } from "./motionCause";

const people = [...DEMO_WORKERS, ...DEMO_HUMANS, ...DEMO_LOBBY_STAFF];

interface Case { motion: Motion; at: number; label: string }

function motionsOf(mission: (typeof DEMO_MISSIONS)[number]): Case[] {
  const s = computeEncounters(mission, people, DEPARTMENTS);
  const out: Case[] = [];
  s.encounters.forEach((e, i) => out.push({ motion: { kind: "encounter", encounter: e }, at: e.t0, label: `${e.kind} ${e.stepId} #${i}` }));
  s.visits.forEach((v, i) => out.push({ motion: { kind: "approval-visit", visit: v }, at: v.t0, label: `visit ${v.worker}→${v.approver} #${i}` }));
  s.approvals.forEach((a, i) => out.push({ motion: { kind: "approval-wait", span: a }, at: a.t0, label: `wait ${a.worker} #${i}` }));
  s.approvers.forEach((a, i) => out.push({ motion: { kind: "approver", span: a }, at: a.t0, label: `approver ${a.approver} #${i}` }));
  for (const v of lobbyVisitsOf(mission)) out.push({ motion: { kind: "lobby", visitId: v.id }, at: v.tEnter, label: `lobby ${v.id}` });
  return out;
}

describe("every motion of the office traces to an item of the feed (spec R-22)", () => {
  for (const mission of DEMO_MISSIONS) {
    it(`${mission.id}: each walk, meeting, page to an approver and visit has a cause in the feed at the moment it starts`, () => {
      const cases = motionsOf(mission);
      expect(cases.length).toBeGreaterThan(5);
      const lacking: string[] = [];
      for (const c of cases) {
        // The feed as it stands the moment the motion begins (the item exists from the step's first handoff or start).
        const feed = demoFeedAt(projectMission(mission, people, Math.min(mission.durationMs, Math.round(c.at) + 1), { ambient: true }));
        if (motionCause(c.motion, mission, feed) === null) lacking.push(c.label);
      }
      expect(lacking).toEqual([]);
    });
  }

  it("a motion with no item in the feed has no cause: nothing is made up", () => {
    const m = DEMO_MISSIONS[0];
    const empty = { items: [] };
    expect(motionCause({ kind: "encounter", encounter: { stepId: m.steps[0].id } }, m, empty)).toBeNull();
    expect(motionCause({ kind: "lobby", visitId: "lobby:nobody:0" }, m, empty)).toBeNull();
    expect(motionCause({ kind: "approver", span: { worker: "nobody", approver: "nobody" } }, m, empty)).toBeNull();
  });

  it("names the step: a hand-over of step s in mission m is the item m:s", () => {
    const m = DEMO_MISSIONS[0];
    const step = m.steps[0];
    const feed = demoFeedAt(projectMission(m, people, m.durationMs - 1, { ambient: true }));
    expect(motionCause({ kind: "encounter", encounter: { stepId: step.id } }, m, feed)).toBe(`${m.id}:${step.id}`);
  });
});
