import { describe, expect, it } from "vitest";
import { useStore } from "./store";
import { projectMission, validateMission } from "./projection";
import { DEMO_MISSIONS } from "@/demo/missions";
import { DEMO_WORKERS } from "@/demo/workers";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEMO_LOBBY_STAFF, FRONT_DESK, FRONT_DESK_ID } from "@/demo/lobby";
import { RECEPTION_SEAT } from "@/demo/layout";
import { RECEPTION } from "@/scene/building/plan";
import { buildPods } from "@/demo/pods";

describe("human colleagues", () => {
  it("are never part of store.workers, so digital KPIs cannot count them", () => {
    const { workers } = useStore.getState();
    const ids = new Set(workers.map((w) => w.id));
    for (const h of [...DEMO_HUMANS, ...DEMO_LOBBY_STAFF]) expect(ids.has(h.id)).toBe(false);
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
    // The team leads, then the front desk at reception (she leads no pod).
    expect(useStore.getState().humans).toEqual([...DEMO_HUMANS, ...DEMO_LOBBY_STAFF]);
  });

  it("the front desk is on the ground floor at the reception counter, facing the entrance, and leads no pod (R-22)", () => {
    useStore.getState().setMode("demo");
    const { humans, workers } = useStore.getState();
    const desk = humans.find((h) => h.id === FRONT_DESK_ID);
    expect(desk).toBe(FRONT_DESK);
    // A lobby seat, not a pod seat: only she has the role (the camera's department box frames pods).
    expect(desk!.seatRole).toBe("reception");
    expect(DEMO_HUMANS.some((h) => h.seatRole !== undefined)).toBe(false);
    expect(desk!.workstation).toEqual(RECEPTION_SEAT);
    expect(RECEPTION_SEAT.position[1]).toBe(0);
    expect(RECEPTION_SEAT.rotationY).toBe(0); // +z, toward the door
    // Behind the counter, beside its centre: the counter is between her and the entrance.
    expect(RECEPTION_SEAT.position[2]).toBeLessThan(RECEPTION.z - RECEPTION.d / 2);
    expect(Math.abs(RECEPTION_SEAT.position[0] - RECEPTION.x)).toBeLessThan(RECEPTION.w / 2);
    // A person who leads nobody has no pod, so the team strip and the pod banners are unchanged.
    const pods = buildPods(workers, humans);
    expect(pods.map((p) => p.headId)).not.toContain(FRONT_DESK_ID);
    expect(pods.map((p) => p.headId).sort()).toEqual(buildPods(workers, DEMO_HUMANS).map((p) => p.headId).sort());
    // No digital worker reports to her, and she owns no step in any mission.
    expect(workers.some((w) => w.supervisorId === FRONT_DESK_ID)).toBe(false);
    for (const m of DEMO_MISSIONS) expect(m.steps.some((s) => s.workerId === FRONT_DESK_ID)).toBe(false);
  });

  it("an unknown approver fails loud", () => {
    const m = DEMO_MISSIONS[0];
    const bad = { ...m, events: m.events.map((e) => (e.type === "approval.requested" ? { ...e, approverId: "nobody" } : e)) };
    expect(() => validateMission(bad, [...DEMO_WORKERS, ...DEMO_HUMANS])).toThrow(/unknown approver/);
  });
});
