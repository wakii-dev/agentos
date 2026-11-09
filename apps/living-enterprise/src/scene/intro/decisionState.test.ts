// @vitest-environment node
/**
 * The tick on the approved page (review, intro 05), read from the mission's own state: for every mission that decides an approval,
 * nothing before the decision, the decider's mark as it lands, gone later; and no tick at all for a rejection.
 */
import { describe, expect, it } from "vitest";
import type { Mission, MissionEvent } from "@/domain/types";
import { useStore } from "@/engine/store";
import { decisionMarkOf, MARK_FADE_IN_MS, MARK_FADE_OUT_MS, MARK_HOLD_MS } from "./decisionState";
import { stateAt } from "./moments";

const s0 = useStore.getState();
type Decided = Extract<MissionEvent, { type: "approval.decided" }>;
const firstApproved = (m: Mission) => m.events.find((e): e is Decided => e.type === "approval.decided" && e.decision === "approved");

describe("the tick on the approved page", () => {
  const missions = s0.missions.filter((m) => firstApproved(m));

  it("has missions to check", () => expect(missions.length).toBeGreaterThan(0));

  for (const m of missions) {
    const d = firstApproved(m)!;
    const at = (t: number) => decisionMarkOf(stateAt(s0, m, t));
    it(`${m.id}: nothing before the decision, the approver's once it lands, faded in, then gone`, () => {
      expect(at(d.t - 1)).toBeNull();
      const landed = at(d.t + MARK_FADE_IN_MS);
      const requested = m.events.find((e) => e.type === "approval.requested" && e.stepId === d.stepId) as Extract<MissionEvent, { type: "approval.requested" }>;
      expect(landed?.approverId).toBe(requested.approverId ?? d.by);
      expect(landed?.opacity).toBeCloseTo(1, 5);
      // Fades in, never pops: half way is between.
      const half = at(d.t + MARK_FADE_IN_MS / 2)!.opacity;
      expect(half).toBeGreaterThan(0.2);
      expect(half).toBeLessThan(0.8);
    });
    it(`${m.id}: gone once the moment has passed, unless a later approval has landed`, () => {
      const later = m.events.some((e) => e.type === "approval.decided" && e.t > d.t && e.t <= d.t + MARK_HOLD_MS + MARK_FADE_OUT_MS + 1);
      if (!later) expect(at(d.t + MARK_HOLD_MS + MARK_FADE_OUT_MS + 1)).toBeNull();
    });
  }

  it("a rejection draws no tick", () => {
    const m = missions[0];
    const d = firstApproved(m)!;
    const no: Decided = { ...d, decision: "rejected" };
    const rejected: Mission = { ...m, events: m.events.map((e) => (e === d ? no : e)).filter((e) => e.type !== "approval.decided" || e.t <= d.t) };
    expect(decisionMarkOf(stateAt(s0, rejected, d.t + MARK_FADE_IN_MS))).toBeNull();
  });
});
