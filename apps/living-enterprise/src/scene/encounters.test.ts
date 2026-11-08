import { describe, expect, it } from "vitest";
import { DEMO_MISSIONS } from "@/demo/missions";
import { DEMO_WORKERS } from "@/demo/workers";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEPARTMENTS } from "@/demo/departments";
import { POD_COLUMNS_X, POD_ROWS_Z } from "@/demo/layout";
import { computeEncounters, poseAt, type ApprovalVisit, type Leg, type MeetEncounter, type Schedule, type WalkEncounter } from "./encounters";
import { localYawTo, talkPose } from "./anchors";
import { blockedAt, closeupSpot, floorObstacles, routePoint } from "./floorplan";

const ACTORS = [...DEMO_WORKERS, ...DEMO_HUMANS];
const schedules = DEMO_MISSIONS.map((m) => ({ m, s: computeEncounters(m, ACTORS, DEPARTMENTS) }));
const boxes = floorObstacles(ACTORS, DEPARTMENTS);
/** Stage 6B: a walk stays on its walker's floor and steers round that floor's furniture only. */
const boxesOfFloor = (y: number) => floorObstacles(ACTORS.filter((a) => a.workstation.position[1] === y), DEPARTMENTS);
const yOf = (id: string) => ACTORS.find((a) => a.id === id)?.workstation.position[1] ?? 0;
const times = (duration: number, step = 1500) => Array.from({ length: Math.floor(duration / step) + 1 }, (_, i) => i * step);
const walks = (s: Schedule) => s.encounters.filter((e): e is WalkEncounter => e.kind === "walk");
/** An automation worker: a station that never leaves its desk (automation/station.ts). */
const station = (id: string) => DEMO_WORKERS.some((w) => w.id === id && w.kind === "automation");
const meets = (s: Schedule) => s.encounters.filter((e): e is MeetEncounter => e.kind === "meet");
/** Visits from scripted missions, gathered when the suites are defined (see "people share the office"). */
const SCRIPTED_VISITS: { s: Schedule; v: ApprovalVisit }[] = [];
/** Every outing on the floor, whatever it was for. */
const legs = (s: Schedule): { who: string; leg: Leg }[] => [
  ...walks(s).map((e) => ({ who: e.from, leg: e })),
  ...meets(s).flatMap((e) => [{ who: e.from, leg: e.visitor }, { who: e.to, leg: e.host }]),
  ...s.visits.map((v) => ({ who: v.worker, leg: v })),
];

describe.each(schedules.map(({ m, s }) => [m.id, m, s] as const))("encounters of %s", (_id, mission, schedule) => {
  it("gives every hand-off exactly one encounter", () => {
    const handoffs = mission.events.filter((e) => e.type === "handoff");
    expect(schedule.encounters).toHaveLength(handoffs.length);
  });

  it("is pure: the same pose in any call order, forward, backward or at random", () => {
    const ts = times(mission.durationMs, 7000);
    const forward = ts.map((t) => ACTORS.map((w) => poseAt(schedule, w.id, t)));
    const backward = [...ts].reverse().map((t) => ACTORS.map((w) => poseAt(schedule, w.id, t))).reverse();
    expect(backward).toEqual(forward);
    const shuffled = ts.map((t, i) => [t, i] as const).sort((a, b) => ((a[0] * 7919) % 1009) - ((b[0] * 7919) % 1009));
    for (const [t, i] of shuffled) expect(ACTORS.map((w) => poseAt(schedule, w.id, t))).toEqual(forward[i]);
  });

  it("rebuilds to an identical schedule", () => {
    expect(computeEncounters(mission, ACTORS, DEPARTMENTS)).toEqual(schedule);
  });

  it("never has anyone leave while their own step is running or awaiting approval", () => {
    const stepOwner = new Map(mission.steps.map((s) => [s.id, s.workerId]));
    const started = new Map<string, number>();
    const spans: { w: string; a: number; b: number }[] = [];
    for (const e of mission.events) {
      if (e.type === "step.started") started.set(e.stepId, e.t);
      if (e.type === "step.completed") spans.push({ w: stepOwner.get(e.stepId) as string, a: started.get(e.stepId) as number, b: e.t });
    }
    for (const e of walks(schedule)) {
      for (const sp of spans.filter((x) => x.w === e.from)) expect(e.t0 < sp.b && sp.a < e.tSat).toBe(false);
    }
    for (const e of meets(schedule)) {
      for (const sp of spans.filter((x) => x.w === e.from)) expect(e.visitor.t0 < sp.b && sp.a < e.visitor.tSat).toBe(false);
      // The host goes to collect the work its step needs, and must be back with some of the step left.
      const received = spans.find((x) => x.w === e.to && mission.steps.some((st) => st.id === e.stepId && st.workerId === x.w) && e.tArrive >= x.a - 8000 && e.tArrive < x.b);
      for (const sp of spans.filter((x) => x.w === e.to && x !== received)) expect(e.host.t0 < sp.b && sp.a < e.host.tSat).toBe(false);
      if (received) expect(e.host.tSat).toBeLessThanOrEqual(received.b);
    }
  });

  it("has the talk begin while the colleague is still working on what was handed over", () => {
    for (const e of [...walks(schedule), ...meets(schedule)]) {
      const owner = mission.steps.find((st) => st.id === e.stepId)?.workerId;
      const sameZone = ACTORS.find((p) => p.id === e.from)?.department === ACTORS.find((p) => p.id === e.to)?.department;
      const done = mission.events.find((x) => x.type === "step.completed" && x.stepId === e.stepId);
      if (done && owner === e.to && !sameZone) expect(e.tArrive).toBeLessThanOrEqual(done.t);
    }
  });

  it("brings everyone back to the desk, seated, by the end of the mission", () => {
    for (const w of ACTORS) {
      const pose = poseAt(schedule, w.id, mission.durationMs);
      expect([pose.x, pose.z, pose.stand]).toEqual([w.workstation.position[0], w.workstation.position[2], 0]);
    }
    for (const { leg } of legs(schedule)) expect(leg.tSat).toBeLessThanOrEqual(mission.durationMs);
  });

  it("keeps people out of two places: at most one engagement per worker at a time", () => {
    for (const w of ACTORS) {
      const mine = schedule.encounters.filter((e) => e.kind !== "brief" && (e.from === w.id || e.to === w.id)).map((e) => {
        if (e.kind === "walk") return e.from === w.id ? [e.t0, e.tSat] : [e.tArrive - 1.2 * schedule.rate, e.tTalkEnd];
        if (e.kind === "meet") { const l = e.from === w.id ? e.visitor : e.host; return [l.t0, l.tSat]; }
        return [e.t0, (e as { t1: number }).t1];
      });
      for (const v of schedule.visits) if (v.worker === w.id) mine.push([v.t0, v.tSat]);
      for (const a of schedule.approvers) if (a.approver === w.id) mine.push([a.t0, a.t1]);
      for (const a of schedule.approvals) if (a.worker === w.id) mine.push([a.t0, a.t1]);
      mine.sort((a, b) => a[0] - b[0]);
      // 1 µs of slack: a host's start is recomputed here as tArrive − lead, which can differ in the last bit.
      for (let i = 1; i < mine.length; i++) expect(mine[i][0]).toBeGreaterThanOrEqual(mine[i - 1][1] - 1e-3);
    }
  });

  it("routes every walk along clear aisles, through no desk, column, furniture or glass", () => {
    for (const { who, leg } of legs(schedule)) {
      const here = boxesOfFloor(yOf(who));
      for (let s = 0; s <= leg.route.length; s += 0.1) {
        const p = routePoint(leg.route, s);
        expect(blockedAt(p.x, p.z, here, 0.2)).toBe(false);
      }
    }
  });

  it("walks at a human pace at the default speed, and moves continuously", () => {
    for (const { who, leg } of legs(schedule)) {
      const metresPerRealSecond = (leg.route.length / (leg.tArrive - leg.tStand)) * schedule.rate;
      expect(metresPerRealSecond).toBeGreaterThan(1);
      expect(metresPerRealSecond).toBeLessThan(1.8);
      let prev = poseAt(schedule, who, leg.t0);
      for (let t = leg.t0; t <= leg.tSat; t += 500) {
        const p = poseAt(schedule, who, t);
        expect(Math.hypot(p.x - prev.x, p.z - prev.z)).toBeLessThan(0.4);
        prev = p;
      }
    }
  });

  it("turns the colleague towards the visitor and shows one bubble per pair", () => {
    for (const e of schedule.encounters) {
      const mid = e.kind === "walk" || e.kind === "meet" ? (e.tArrive + e.tTalkEnd) / 2 - 1 : e.t0 + 1;
      const sender = poseAt(schedule, e.from, mid);
      const receiver = poseAt(schedule, e.to, mid);
      // KINDS: a station says nothing; the packet carries the work (premise change, 2026-11-08).
      expect(sender.speech).toEqual(station(e.from) ? null : e.label);
      expect(receiver.speech).toBeNull();
      if (e.kind === "walk" || e.kind === "meet") { expect(receiver.activity).toBe("listening"); expect(receiver.look).not.toBeNull(); }
      if (e.kind === "meet") { expect(receiver.stand).toBe(1); expect(sender.stand).toBe(1); }
      if (e.kind === "call") { expect(sender.callPartner).toBe(e.to); expect(receiver.callPartner).toBe(e.from); }
    }
  });

  it("with reduced motion nobody walks or stands: heads turn and bubbles show", () => {
    for (const t of times(mission.durationMs, 3000)) {
      for (const w of ACTORS) {
        const p = poseAt(schedule, w.id, t, true);
        expect(p.stride).toBeNull();
        expect(p.stand).toBe(0);
        expect([p.x, p.z]).toEqual([w.workstation.position[0], w.workstation.position[2]]);
      }
    }
  });

  it("never moves an offline worker", () => {
    const offline = DEMO_WORKERS.filter((w) => w.baseState === "OFFLINE");
    expect(offline.length).toBeGreaterThan(0);
    for (const w of offline) {
      for (const t of times(mission.durationMs, 5000)) {
        const p = poseAt(schedule, w.id, t);
        expect([p.x, p.z, p.stand, p.activity]).toEqual([w.workstation.position[0], w.workstation.position[2], 0, "desk"]);
      }
    }
  });

  it("stands a worker awaiting approval, with the document, facing who decides", () => {
    for (const a of schedule.approvals) {
      const p = poseAt(schedule, a.worker, (a.t0 + a.t1) / 2);
      if (p.activity === "calling") continue;
      expect(p.activity).toBe("approval");
      expect(p.stand).toBe(1);
      expect(p.carrying).toBe(true);
      expect(p.look).toEqual(a.look);
    }
  });
});

describe("the schedule as a whole", () => {
  it("never has anyone cross the whole floor for one page: a long way is a call", () => {
    for (const e of schedules.flatMap(({ s }) => walks(s))) expect(e.route.length).toBeLessThanOrEqual(30);
  });
});

describe("people share the office: any pairing, and the approval scene", () => {
  // On the sender's floor (Stage 6B): a colleague on another floor is always a call.
  const human = (id: string, x: number, z: number) => ({ id, department: DEMO_WORKERS[0].department, workstation: { position: [x, sy, z] as [number, number, number], rotationY: 0 }, baseState: "IDLE" as const });
  const base = DEMO_MISSIONS[0];
  const worker = DEMO_WORKERS[0];
  const [wx, , wz] = worker.workstation.position;
  const stepOf = base.steps.find((st) => st.workerId === worker.id) ?? base.steps[0];
  const senderId = stepOf.workerId;
  const sender = DEMO_WORKERS.find((w) => w.id === senderId) ?? worker;
  const [sx, sy, sz] = sender.workstation.position;
  /** A minimal script: a step, a request to a named approver, a decision, then done. */
  const scripted = (approverId: string, gapMs: number) => ({
    ...base,
    durationMs: 400_000,
    steps: [stepOf],
    events: [
      { t: 1000, type: "mission.started" as const },
      { t: 2000, type: "step.started" as const, stepId: stepOf.id },
      { t: 10_000, type: "approval.requested" as const, stepId: stepOf.id, title: { vi: "Xin duyệt", en: "Please sign" }, risk: "med" as const, approverId },
      { t: 10_000 + gapMs, type: "approval.decided" as const, stepId: stepOf.id, decision: "approved" as const, by: "role" },
      { t: 380_000, type: "step.completed" as const, stepId: stepOf.id },
      { t: 390_000, type: "mission.completed" as const, outcome: { vi: "", en: "" } },
    ],
  });
  const near = human("h_near", Math.max(-20, Math.min(20, sx + 4)), Math.max(-13, Math.min(13, sz + 3)));
  const far = human("h_far", sx > 0 ? -21 : 21, sz > 0 ? -2 : 13);
  const roster = (h: ReturnType<typeof human>) => [...DEMO_WORKERS, h];
  // Collected while the suite is defined, for "the approval scene" (KINDS: the demo's own approvals are packets).
  const nearVisit = computeEncounters(scripted(near.id, 120_000), roster(near), DEPARTMENTS);
  SCRIPTED_VISITS.push(...nearVisit.visits.map((v) => ({ s: nearVisit, v })));

  it("walks the document to a nearby approver, stands with it, and comes back by the end of the step", () => {
    const s = computeEncounters(scripted(near.id, 120_000), roster(near), DEPARTMENTS);
    expect(s.visits).toHaveLength(1);
    const v = s.visits[0];
    const during = poseAt(s, sender.id, (v.tArrive + v.tDecided) / 2);
    expect(during.activity).toBe("presenting");
    expect(during.carrying).toBe(true);
    expect(during.stand).toBe(1);
    expect([during.x, during.z]).toEqual(v.spot);
    expect(poseAt(s, near.id, (v.tArrive + v.tDecided) / 2).activity).toBe("reviewing");
    expect(poseAt(s, near.id, v.tDecided + 500).activity).toBe("signing");
    expect(v.tSat).toBeLessThanOrEqual(380_000);
    const after = poseAt(s, sender.id, v.tSat);
    expect([after.x, after.z, after.stand]).toEqual([sx, sz, 0]);
  });

  it("asks from beside the desk when the approver is too far to reach in time, facing them", () => {
    const s = computeEncounters(scripted(far.id, 60_000), roster(far), DEPARTMENTS);
    expect(s.visits).toHaveLength(0);
    expect(s.approvals).toHaveLength(1);
    const p = poseAt(s, sender.id, 40_000);
    expect(p.activity).toBe("approval");
    expect(p.look).toEqual([far.workstation.position[0], far.workstation.position[2]]);
    expect(poseAt(s, far.id, 40_000).activity).toBe("reviewing");
  });

  it("hands work to and from a human exactly as between digital workers", () => {
    const mission = {
      ...base,
      durationMs: 400_000,
      steps: [stepOf],
      events: [
        { t: 1000, type: "mission.started" as const },
        { t: 5000, type: "handoff" as const, stepId: stepOf.id, from: near.id, to: sender.id, label: { vi: "Của anh đây", en: "Here you go" } },
        { t: 390_000, type: "mission.completed" as const, outcome: { vi: "", en: "" } },
      ],
    };
    const s = computeEncounters(mission, roster(near), DEPARTMENTS);
    expect(s.encounters).toHaveLength(1);
    expect(s.encounters[0].kind).toBe("walk");
    const e = s.encounters[0];
    if (e.kind !== "walk") throw new Error("expected a walk");
    expect(poseAt(s, near.id, (e.tStand + e.tArrive) / 2).activity).toBe("walking");
    expect(poseAt(s, near.id, (e.tArrive + e.tTalkEnd) / 2 - 1).speech).toEqual(e.label);
  });

  it("is pure with humans on the floor too", () => {
    const s = computeEncounters(scripted(near.id, 120_000), roster(near), DEPARTMENTS);
    const ts = [150_000, 20_000, 300_000, 20_000, 150_000];
    const seen = ts.map((t) => poseAt(s, sender.id, t));
    expect(seen[0]).toEqual(seen[4]);
    expect(seen[1]).toEqual(seen[3]);
  });

  it("keeps working in Live Mode's empty roster of humans", () => {
    expect(() => computeEncounters(base, DEMO_WORKERS, DEPARTMENTS)).not.toThrow();
    expect(wx === wx && wz === wz).toBe(true);
  });
});

describe("how people hand work over, across every mission", () => {
  const all = schedules.flatMap(({ s }) => s.encounters);
  /** A person's pod: a digital worker's lead, or a lead themselves. */
  const pod = (id: string) => { const p = ACTORS.find((x) => x.id === id); return p && "supervisorId" in p && p.supervisorId ? p.supervisorId : id; };

  // 40%, down from 50% (owner-authorised with the team pods): teammates always walk over, but a hop between
  // two pods is 15 to 34 m and most are calls. No layout moved it to 50% except by chance (0.38 to 0.49).
  // KINDS (2026-11-08, premise change): an automation worker is a station and never leaves its desk, so
  // its handoffs are packets; a video call is still the exception. Counted: in person, or a packet.
  it("does at least 40% of all handoffs in person or as a packet to or from a station, not by call", () => {
    const direct = all.filter((e) => e.kind === "walk" || e.kind === "meet" || e.kind === "packet").length;
    expect(direct / all.length).toBeGreaterThanOrEqual(0.4);
  });

  it("always goes over to a colleague in the same pod, unless one of them is a station (Stage 5: a zone may hold several pods)", () => {
    for (const e of all) if (pod(e.from) === pod(e.to)) expect(e.kind).toBe(station(e.from) || station(e.to) ? "packet" : "walk");
  });

  it("keeps video calls for people who are genuinely far apart: in another pod, at least one pod pitch away", () => {
    // Stage 5: pods stand one pitch apart (10 m across, 9.2 m between rows, src/demo/layout.ts); a call never
    // replaces a walk inside a pod, nor between two people closer than one pod pitch.
    const rows = Object.values(POD_ROWS_Z).sort((x, y) => x - y);
    const pitch = Math.min(...POD_COLUMNS_X.slice(1).map((x, i) => x - POD_COLUMNS_X[i]), ...rows.slice(1).map((z, i) => z - rows[i]));
    const seat = (id: string) => ACTORS.find((p) => p.id === id)?.workstation.position as readonly number[];
    for (const e of all.filter((x) => x.kind === "call")) {
      expect(pod(e.from), `${e.from} → ${e.to}`).not.toBe(pod(e.to));
      expect(Math.hypot(seat(e.from)[0] - seat(e.to)[0], seat(e.from)[2] - seat(e.to)[2])).toBeGreaterThanOrEqual(pitch);
    }
  });

  it("takes most documents a person asks for to the approver in person; a station's arrive as a packet", () => {
    const asked = schedules.flatMap(({ s }) => s.approvers);
    for (const a of asked) expect(a.byPacket, a.worker).toBe(station(a.worker));
    const byPeople = asked.filter((a) => !a.byPacket);
    const visits = schedules.reduce((n, { s }) => n + s.visits.length, 0);
    if (byPeople.length > 0) expect(visits / byPeople.length).toBeGreaterThanOrEqual(0.5);
  });
});

describe("automation workers are stations (KINDS)", () => {
  const stations = DEMO_WORKERS.filter((w) => w.kind === "automation");

  it("no automation worker ever leaves its station across all missions", () => {
    expect(stations.length).toBeGreaterThan(0);
    for (const { m, s } of schedules) {
      for (const w of stations) {
        for (const t of times(m.durationMs, 1000)) {
          const p = poseAt(s, w.id, t);
          expect([p.x, p.z, p.stand, p.stride, p.activity], `${m.id} ${w.id} at ${t}`).toEqual([w.workstation.position[0], w.workstation.position[2], 0, null, "desk"]);
        }
      }
    }
  });

  it("hands work to and from a station only as a packet: no walk, meeting, call, visit or standing wait", () => {
    for (const { s } of schedules) {
      for (const e of s.encounters) if (station(e.from) || station(e.to)) expect(e.kind, `${e.from} → ${e.to}`).toBe("packet");
      for (const e of s.encounters) if (e.kind === "packet") expect(station(e.from) || station(e.to)).toBe(true);
      for (const v of s.visits) expect(station(v.worker)).toBe(false);
      for (const a of s.approvals) expect(station(a.worker)).toBe(false);
    }
  });

  it("has the person at the other end of a packet turn to the station, and the approver review it without a call", () => {
    for (const { s } of schedules) {
      for (const e of s.encounters.filter((x) => x.kind === "packet")) {
        const person = station(e.from) ? e.to : e.from;
        if (station(person)) continue;
        const other = s.seats.get(person === e.from ? e.to : e.from);
        const p = poseAt(s, person, e.t0 + 1);
        expect(p.look).toEqual(other ? [other.x, other.z] : null);
        expect(p.stand).toBe(0);
      }
      for (const a of s.approvers.filter((x) => x.byPacket)) {
        const p = poseAt(s, a.approver, (a.t0 + a.tDecided) / 2);
        expect(p.activity).toBe("reviewing");
        expect(p.callPartner).toBeNull();
      }
    }
  });
});

describe("the close-up", () => {
  it("looks at every person's face from the front and to one side, clear of their monitor", () => {
    for (const p of ACTORS) {
      const spot = closeupSpot(p, boxes);
      expect(blockedAt(spot[0], spot[1], boxes, 0)).toBe(false);
      const dx = spot[0] - p.workstation.position[0];
      const dz = spot[1] - p.workstation.position[2];
      const r = p.workstation.rotationY;
      const localX = dx * Math.cos(r) - dz * Math.sin(r);
      const localZ = dx * Math.sin(r) + dz * Math.cos(r);
      // In front of them, never behind; off to one side, so the monitor does not stand in the way.
      expect(localZ).toBeGreaterThan(0.29);
      const atMonitor = localX * ((0.965 - 0.29) / (localZ - 0.29));
      expect(Math.abs(atMonitor)).toBeGreaterThan(0.34);
    }
  });
});

describe("the two-shot of a visitor and their colleague", () => {
  const chairs = new Map(ACTORS.map((p) => [p.id, p]));
  const pairs = schedules.flatMap(({ s }) => [
    ...walks(s).map((e) => ({ host: e.to, spot: e.spot })),
    ...s.visits.map((v) => ({ host: v.approver, spot: v.spot })),
  ]);

  it("shows the seated colleague's face, not the back of their head", () => {
    // KINDS: stations receive no visitors, so the demo has fewer in-person pairs (premise: at least one, was 10).
    expect(pairs.length).toBeGreaterThan(0);
    for (const { host, spot } of pairs) {
      const p = chairs.get(host);
      if (!p) throw new Error(`unknown ${host}`);
      const pose = talkPose(spot, p, boxes);
      // How far the head can turn towards the visitor: 46° at the chest and 43° at the neck.
      const turn = Math.max(-1.55, Math.min(1.55, localYawTo(p, [spot[0], 0, spot[1]])));
      const bearing = localYawTo(p, pose.position);
      const off = Math.abs(Math.atan2(Math.sin(bearing - turn), Math.cos(bearing - turn)));
      expect(off).toBeLessThan((100 * Math.PI) / 180);
    }
  });
});

describe("the moment a step fails", () => {
  const failing = schedules.flatMap(({ m, s }) => s.failures.map((f) => ({ m, s, f })));

  it("exists in the demo missions", () => {
    expect(failing.length).toBeGreaterThan(0);
  });

  it("finds the person at their desk, seated, through the failure and for a while after", () => {
    for (const { s, f } of failing) {
      const seat = s.seats.get(f.worker);
      if (!seat) throw new Error(`no seat for ${f.worker}`);
      for (let t = f.t - 1.5 * s.rate; t <= f.t + s.reactMs; t += s.reactMs / 8) {
        const p = poseAt(s, f.worker, t);
        expect([p.x, p.z, p.stand]).toEqual([seat.x, seat.z, 0]);
      }
    }
  });
});

describe("the approval scene, after the decision", () => {
  // KINDS: every demo approval is asked by a station (a packet, no visit), so the scene is checked on any
  // visit the demo still has and on the scripted visit of "people share the office" below.
  it("runs signing, handing back and returning, with the page changing hands", () => {
    const visits = [...schedules.flatMap(({ s }) => s.visits.map((v) => ({ s, v }))), ...SCRIPTED_VISITS];
    expect(visits.length).toBeGreaterThan(0);
    for (const { s, v } of visits) {
      const a = s.approvers.find((x) => x.approver === v.approver && x.worker === v.worker);
      if (!a) throw new Error("no approver span");
      expect(poseAt(s, v.worker, v.tDecided - 1).carrying).toBe(true);
      expect(poseAt(s, v.approver, v.tDecided - 1).activity).toBe("reviewing");
      expect(poseAt(s, v.approver, v.tDecided + 1).activity).toBe("signing");
      expect(poseAt(s, v.worker, v.tDecided + 1).carrying).toBe(false);
      expect(poseAt(s, v.approver, a.tSigned + 1).activity).toBe("handing");
      expect(poseAt(s, v.worker, a.tSigned + 1).activity).toBe("receiving");
      expect(poseAt(s, v.worker, v.tHanded + 1).activity).toBe("walking");
      expect(poseAt(s, v.worker, v.tHanded + 1).carrying).toBe(true);
    }
  });
});
