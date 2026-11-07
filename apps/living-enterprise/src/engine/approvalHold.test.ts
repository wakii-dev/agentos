import { beforeEach, describe, expect, it } from "vitest";
import { holdAtApproval, useStore } from "./store";

function gated() {
  const s = useStore.getState();
  const m = s.missions.find((x) => x.events.some((e) => e.type === "approval.decided"));
  if (!m) throw new Error("test needs a mission with an approval gate");
  const ev = m.events.find((e) => e.type === "approval.decided");
  if (!ev || ev.type !== "approval.decided") throw new Error("no approval.decided event");
  return { m, ev };
}

function runToEnd() {
  for (let i = 0; i < 4000 && useStore.getState().playback === "running"; i++) {
    const before = useStore.getState().tMs;
    useStore.getState().tick(250);
    if (useStore.getState().tMs === before) break; // held
  }
}

describe("executive approval gate", () => {
  beforeEach(() => { useStore.getState().setPresentation({ active: false, scene: 0 }); });

  it("holds just before the decision until granted, without dropping earlier time", () => {
    const { m, ev } = gated();
    expect(holdAtApproval(m, ev.t - 5000, ev.t + 5000, [])).toBe(ev.t - 1);
    expect(holdAtApproval(m, ev.t - 5000, ev.t - 2000, [])).toBe(ev.t - 2000);
    expect(holdAtApproval(m, ev.t - 5000, ev.t + 5000, [ev.stepId])).toBe(ev.t + 5000);
  });

  it("an executive-started mission waits at the gate, then finishes after approval", () => {
    const { m, ev } = gated();
    useStore.getState().startMission(m.id);
    runToEnd();
    const held = useStore.getState();
    expect(held.playback).toBe("running");
    expect(held.tMs).toBe(ev.t - 1);
    expect(held.snapshot.pendingApprovalStepId).toBe(ev.stepId);

    useStore.getState().grantApproval(ev.stepId);
    for (let guard = 0; guard < 20 && useStore.getState().playback === "running"; guard++) {
      runToEnd();
      const p = useStore.getState().snapshot.pendingApprovalStepId;
      if (p) useStore.getState().grantApproval(p);
    }
    expect(useStore.getState().playback).toBe("finished");
    expect(useStore.getState().snapshot.steps[ev.stepId].approval?.decision).toBeDefined();
  });

  it("restarting clears grants, so the same run waits again (determinism)", () => {
    const { m, ev } = gated();
    useStore.getState().startMission(m.id);
    useStore.getState().grantApproval(ev.stepId);
    useStore.getState().startMission(m.id);
    expect(useStore.getState().approvalsGranted).toEqual([]);
    runToEnd();
    expect(useStore.getState().tMs).toBe(ev.t - 1);
  });

  it("Presentation Mode and scrubbing are not held", () => {
    const { m, ev } = gated();
    useStore.getState().startMission(m.id);
    useStore.getState().seek(ev.t + 1000);
    expect(useStore.getState().tMs).toBe(ev.t + 1000);
    useStore.getState().startMission(m.id);
    useStore.getState().setPresentation({ active: true, scene: 2 });
    useStore.getState().seek(ev.t - 1);
    useStore.getState().resume();
    useStore.getState().tick(250);
    expect(useStore.getState().tMs).toBeGreaterThan(ev.t);
  });
});
