import { describe, expect, it } from "vitest";
import { useStore } from "./store";
import { projectMission, validateMission } from "./projection";
import { DEMO_MISSIONS } from "@/demo/missions";
import { DEMO_WORKERS } from "@/demo/workers";
import { DEMO_HUMANS } from "@/demo/humans";

describe("human colleagues", () => {
  it("are never part of store.workers, so digital KPIs cannot count them", () => {
    const { workers } = useStore.getState();
    const ids = new Set(workers.map((w) => w.id));
    for (const h of DEMO_HUMANS) expect(ids.has(h.id)).toBe(false);
  });

  it("never own a mission step and never consume tokens", () => {
    const humanIds = new Set(DEMO_HUMANS.map((h) => h.id));
    for (const m of DEMO_MISSIONS) {
      for (const s of m.steps) expect(humanIds.has(s.workerId)).toBe(false);
      const end = projectMission(m, [...DEMO_WORKERS, ...DEMO_HUMANS], m.durationMs);
      for (const id of humanIds) expect(end.tokensByWorker[id]).toBeUndefined();
    }
  });

  it("are removed in Live Mode and restored in Demo Mode", () => {
    useStore.getState().setMode("live");
    expect(useStore.getState().humans).toEqual([]);
    useStore.getState().setMode("demo");
    expect(useStore.getState().humans).toEqual(DEMO_HUMANS);
  });

  it("an unknown approver fails loud", () => {
    const m = DEMO_MISSIONS[0];
    const bad = { ...m, events: m.events.map((e) => (e.type === "approval.requested" ? { ...e, approverId: "nobody" } : e)) };
    expect(() => validateMission(bad, [...DEMO_WORKERS, ...DEMO_HUMANS])).toThrow(/unknown approver/);
  });
});
