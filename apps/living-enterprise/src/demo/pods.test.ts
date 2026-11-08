import { describe, expect, it } from "vitest";
import { DEMO_HUMANS, DEMO_HUMAN_BY_ID } from "./humans";
import { DEMO_PODS, POD_REACH_M, buildPods, podOf } from "./pods";
import { DEMO_WORKERS, DEMO_WORKER_BY_ID } from "./workers";

type Desk = { id: string; workstation: { position: readonly [number, number, number]; rotationY: number } };
const desk = (id: string): Desk => (DEMO_HUMAN_BY_ID[id] ?? DEMO_WORKER_BY_ID[id]) as Desk;
/** Plan distance on one floor; desks on different floors (Stage 6B) are never neighbours. */
const dist = (a: Desk, b: Desk) => (a.workstation.position[1] !== b.workstation.position[1] ? Infinity
  : Math.hypot(a.workstation.position[0] - b.workstation.position[0], a.workstation.position[2] - b.workstation.position[2]));
const forward = (d: Desk): [number, number] => [Math.sin(d.workstation.rotationY), Math.cos(d.workstation.rotationY)];
/** Smallest angle between two headings, radians. */
const turn = (a: number, b: number) => Math.abs(Math.atan2(Math.sin(a - b), Math.cos(a - b)));
const at = (id: string, x: number, z: number, supervisorId?: string) => ({ id, supervisorId, workstation: { position: [x, 0, z] as [number, number, number], rotationY: 0 } });

describe("buildPods", () => {
  it("names a pod after its head, lists the people they lead in roster order, and puts the centre at the mean desk", () => {
    const pods = buildPods(
      [at("w1", 4, 0, "h1"), at("w2", 0, 6, "h2"), at("w3", 8, 3, "h1")],
      [at("h1", 0, 0), at("h2", 2, 2), at("h3", 9, 9)],
    );
    expect(pods.map((p) => p.headId)).toEqual(["h1", "h2"]); // h3 leads nobody
    expect(pods[0]).toEqual({ headId: "h1", memberIds: ["w1", "w3"], centre: [4, 1] }); // (0+4+8)/3, (0+0+3)/3
    expect(pods[1]).toEqual({ headId: "h2", memberIds: ["w2"], centre: [1, 4] });
  });

  it("leaves a worker without a supervisor in no pod, which is Live Mode's whole roster", () => {
    expect(buildPods([at("w1", 1, 1), at("w2", 2, 2)], [])).toEqual([]);
    expect(buildPods([at("w1", 1, 1)], [at("h1", 0, 0)])).toEqual([]);
  });

  it("fails loud on a supervisor who is not on the floor", () => {
    expect(() => buildPods([at("w1", 1, 1, "ghost")], [at("h1", 0, 0)])).toThrow(/ghost/);
  });

  it("has no pods, and does not throw, when nobody is on the floor but workers still carry a demo supervisor (Live Mode switch)", () => {
    expect(buildPods([at("w1", 1, 1, "h1")], [])).toEqual([]);
  });
});

describe("the demo pods", () => {
  it("are one per person, and cover every digital worker exactly once", () => {
    expect(DEMO_PODS.map((p) => p.headId)).toEqual(DEMO_HUMANS.map((h) => h.id));
    expect(DEMO_PODS).toHaveLength(DEMO_HUMANS.length);
    const members = DEMO_PODS.flatMap((p) => p.memberIds);
    expect([...members].sort()).toEqual(DEMO_WORKERS.map((w) => w.id).sort());
    expect(new Set(members).size).toBe(DEMO_WORKERS.length);
    for (const p of DEMO_PODS) {
      expect(p.memberIds.length, p.headId).toBeGreaterThanOrEqual(4);
      expect(p.memberIds.length, p.headId).toBeLessThanOrEqual(8);
    }
  });

  it("answer podOf the same for the head and for every member", () => {
    for (const pod of DEMO_PODS) {
      expect(podOf(pod.headId)).toBe(pod);
      for (const id of pod.memberIds) expect(podOf(id)).toBe(pod);
    }
  });

  it("answer null for someone in no pod, and take another roster's pods", () => {
    expect(podOf("w_nobody")).toBeNull();
    expect(podOf("")).toBeNull();
    const other = buildPods([at("w1", 1, 1, "h1")], [at("h1", 0, 0)]);
    expect(podOf("w1", other)?.headId).toBe("h1");
    expect(podOf("w_coordinator", other)).toBeNull();
    expect(podOf("w1", [])).toBeNull();
  });

  it("put the AMS coordinator and all its parallel runs in the AMS pod, with the lead", () => {
    const pod = podOf("w_coordinator");
    expect(pod?.headId).toBe("h_ams_lead");
    const runs = DEMO_WORKERS.filter((w) => w.instanceOf === "w_coordinator").map((w) => w.id);
    expect(runs.length).toBeGreaterThan(1);
    expect(pod?.memberIds.slice(0, runs.length)).toEqual(runs);
    for (const id of pod?.memberIds ?? []) expect(DEMO_WORKER_BY_ID[id].department, id).toBe("it_ops");
  });

  it("have their centre at the mean of their desks, inside the pod's reach", () => {
    for (const pod of DEMO_PODS) {
      const desks = [pod.headId, ...pod.memberIds].map(desk);
      expect(pod.centre[0]).toBeCloseTo(desks.reduce((a, d) => a + d.workstation.position[0], 0) / desks.length, 10);
      expect(pod.centre[1]).toBeCloseTo(desks.reduce((a, d) => a + d.workstation.position[2], 0) / desks.length, 10);
      for (const d of desks) expect(Math.hypot(d.workstation.position[0] - pod.centre[0], d.workstation.position[2] - pod.centre[1]), d.id).toBeLessThan(4.5);
    }
  });
});

describe("the pods read as teams from above", () => {
  it(`keep every digital worker within ${POD_REACH_M} m of the person they follow (two rows of up to four behind them)`, () => {
    for (const pod of DEMO_PODS) for (const id of pod.memberIds) expect(dist(desk(pod.headId), desk(id)), id).toBeLessThanOrEqual(POD_REACH_M);
  });

  it("sit in one department zone each, so the roster groups the same people the floor does", () => {
    for (const pod of DEMO_PODS) {
      const zone = DEMO_HUMAN_BY_ID[pod.headId].department;
      for (const id of pod.memberIds) expect(DEMO_WORKER_BY_ID[id].department, id).toBe(zone);
    }
    // A zone may hold several pods (AMS & IT holds three, side by side in one row). R3 DENSITY: FPT Shop's and the pharmacies' three
    // teams stand in an L (two in a row, the third in the row or column beside), so the What-If split view still frames the team from over its
    // floor (scene/parallel/frame.test.ts). Rule: every pod of a department shares a row (same head z) or a column (same head x) with
    // another pod of it.
    for (const d of new Set(DEMO_PODS.map((p) => DEMO_HUMAN_BY_ID[p.headId].department))) {
      const heads = DEMO_PODS.filter((p) => DEMO_HUMAN_BY_ID[p.headId].department === d).map((p) => desk(p.headId).workstation.position);
      if (heads.length < 2) continue;
      for (const h of heads) expect(heads.some((o) => o !== h && (Math.abs(o[2] - h[2]) < 0.01 || Math.abs(o[0] - h[0]) < 0.01)), d).toBe(true);
    }
  });

  it("are at least 7 m apart, centre to centre, on the same floor", () => {
    const y = (headId: string) => desk(headId).workstation.position[1];
    for (let i = 0; i < DEMO_PODS.length; i++) {
      for (let j = i + 1; j < DEMO_PODS.length; j++) {
        if (y(DEMO_PODS[i].headId) !== y(DEMO_PODS[j].headId)) continue;
        const a = DEMO_PODS[i].centre, b = DEMO_PODS[j].centre;
        expect(Math.hypot(a[0] - b[0], a[1] - b[1]), `${DEMO_PODS[i].headId} ↔ ${DEMO_PODS[j].headId}`).toBeGreaterThanOrEqual(7);
      }
    }
  });

  it("keep each desk's nearest neighbour inside its own pod", () => {
    const all = DEMO_PODS.flatMap((p) => [p.headId, ...p.memberIds]);
    for (const id of all) {
      const nearest = all.filter((o) => o !== id).sort((a, b) => dist(desk(id), desk(a)) - dist(desk(id), desk(b)))[0];
      expect(podOf(nearest), `${id} → ${nearest}`).toBe(podOf(id));
    }
  });

  it("have everyone in a pod face roughly the same way", () => {
    for (const pod of DEMO_PODS) {
      const head = desk(pod.headId).workstation.rotationY;
      for (const id of pod.memberIds) expect(turn(desk(id).workstation.rotationY, head), id).toBeLessThanOrEqual(0.35);
    }
  });

  it("put the person at the head: no member stands ahead of them", () => {
    for (const pod of DEMO_PODS) {
      const head = desk(pod.headId);
      const [fx, fz] = forward(head);
      for (const id of pod.memberIds) {
        const d = desk(id);
        const ahead = (d.workstation.position[0] - head.workstation.position[0]) * fx + (d.workstation.position[2] - head.workstation.position[2]) * fz;
        expect(ahead, id).toBeLessThanOrEqual(0.01);
      }
    }
  });
});
