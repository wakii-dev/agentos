/**
 * Office life (scene/officeLife/**, demo/officeLife.ts): free staff leave their desk now and then, walk to a layout
 * destination, stay a while and come back. Every guarantee of the slice, on every Demo mission:
 *
 *   pure        the same plan and the same pose whatever the order of the questions
 *   who         never anyone the mission or the lobby needs, an offline or an automation worker; never a digital worker
 *               during its background handoffs (engine/ambient.ts); a visited colleague stays at their desk
 *   how many    3 to 5 away per floor at every moment, nobody starting to get up within 3.5 s of anyone else on the floor
 *   zones       the café and the collaboration tables taken at every moment of the mission
 *   where       layout destinations only; aisle routes through no desk, wall or fixture, on the walker's own floor and side
 *               of the section line; never within CLEAR_M of anyone else up and about (office life, a mission's walkers,
 *               the lobby's visitors)
 *   motion      walking pace, eased start and stop, facing the way, stand and position continuous: nothing pops
 *   edges       the idle office (t = 0) and the finished one (t = end) have nobody walking
 *   Demo only   Live Mode, reduced motion and a quiet office have none of it, and nothing that computes a number reads it
 */
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import { DEMO_MISSIONS } from "@/demo/missions";
import { DEMO_WORKERS } from "@/demo/workers";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEMO_LOBBY_STAFF, lobbyAt } from "@/demo/lobby";
import { DEPARTMENTS } from "@/demo/departments";
import { OFFICE_LIFE, officeLifeBusy } from "@/demo/officeLife";
import { AMBIENT_LINK_MS, AMBIENT_SLOT_MS, ambientAt } from "@/engine/ambient";
import { missionActorIds } from "@/engine/projection";
import { FLOORS, type FloorIndex } from "@/engine/levels";
import { useStore } from "@/engine/store";
import { computeEncounters, poseAt, poseNow, scheduleOf, STAND_S } from "../encounters";
import { blockedAt, BODY_RADIUS, floorOfSeat, fromSeat, routePoint, VISIT_SPOTS } from "../floorplan";
import { fixturesOn } from "../building/plan";
import { LIFE, resetLife } from "../life/lifeState";
import { lobbyRoutes, visitorPose } from "../life/lobbyPose";
import { CLEAR_M } from "./book";
import { lifePose, lifePoseNow, officeLifeOf } from "./index";
import { awayAt, presentAt, type Outing } from "./outing";
import { allOutings, floorBoxes, laneGroups, planOfficeLife } from "./plan";
import { sideOf, spotsOn, STOOL_SEAT_Y } from "./spots";

/** The store's Demo roster, in its order (workers, then the people on the floor). */
const PEOPLE = [...DEMO_WORKERS, ...DEMO_HUMANS, ...DEMO_LOBBY_STAFF];
const BY_ID = new Map(PEOPLE.map((p) => [p.id, p]));
const PLANS = DEMO_MISSIONS.map((m) => {
  const schedule = computeEncounters(m, PEOPLE, DEPARTMENTS);
  const life = planOfficeLife({ mission: m, people: PEOPLE, departments: DEPARTMENTS, schedule });
  return { m, schedule, life, outings: allOutings(life) };
});
const STEP = 500;
const times = (d: number, step = STEP) => Array.from({ length: Math.floor(d / step) + 1 }, (_, i) => i * step);
const transits = (o: Outing): [number, number][] => [[o.t0, o.tSettled], [o.tUp, o.tSat]].filter(([a, b]) => Number.isFinite(a) && Number.isFinite(b)) as [number, number][];

afterEach(() => resetLife());

describe.each(PLANS.map((p) => [p.m.id, p] as const))("office life in %s", (_id, { m, schedule, life, outings }) => {
  const rate = life.rate;
  const D = m.durationMs;

  it("has people leave their desks on every floor: zone stays and errands, people and digital workers", () => {
    for (const f of FLOORS) {
      const on = outings.filter((o) => o.floor === f);
      expect(on.length, `floor ${f}`).toBeGreaterThanOrEqual(8);
      expect(on.some((o) => o.purpose === "seat"), `floor ${f} seat`).toBe(true);
      expect(on.some((o) => !o.sit), `floor ${f} standing`).toBe(true);
      expect(on.some((o) => "kind" in BY_ID.get(o.worker)! && (BY_ID.get(o.worker) as { kind: string }).kind === "ai"), `floor ${f} AI`).toBe(true);
    }
    expect(outings.some((o) => !("kind" in BY_ID.get(o.worker)!))).toBe(true);
  });

  it("is pure: planned again it is the same, and a pose is the same in any order of asking", () => {
    const again = planOfficeLife({ mission: m, people: PEOPLE, departments: DEPARTMENTS, schedule });
    expect(allOutings(again)).toEqual(outings);
    const ids = [...new Set(outings.flatMap((o) => [o.worker, ...(o.host ? [o.host] : [])]))];
    const ts = times(D, 7_000);
    const forward = ts.map((t) => ids.map((id) => lifePose(life, id, t)));
    const backward = [...ts].reverse().map((t) => ids.map((id) => lifePose(again, id, t))).reverse();
    expect(backward).toEqual(forward);
  });

  it("never moves anyone the mission or the lobby needs, an offline or an automation worker", () => {
    const busy = officeLifeBusy(m);
    for (const o of outings) {
      for (const id of [o.worker, ...(o.host ? [o.host] : [])]) {
        const p = BY_ID.get(id)!;
        expect(busy.has(id), id).toBe(false);
        expect(p.baseState, id).not.toBe("OFFLINE");
        expect("kind" in p && p.kind === "automation", id).toBe(false);
      }
    }
    for (const id of busy) for (const t of times(D, 5_000)) expect(lifePose(life, id, t), `${id} at ${t}`).toBeNull();
  });

  it("keeps a digital worker at its desk through every background handoff it is part of", () => {
    const links = new Map<string, [number, number][]>();
    const seen = new Set<string>();
    for (let t = 0; t <= D + AMBIENT_SLOT_MS; t += AMBIENT_SLOT_MS) {
      for (const l of ambientAt(t, PEOPLE, missionActorIds(m)).links) {
        if (seen.has(l.stepId)) continue;
        seen.add(l.stepId);
        const a = t - l.progress * AMBIENT_LINK_MS;
        for (const id of [l.from, l.to]) links.set(id, [...(links.get(id) ?? []), [a, a + AMBIENT_LINK_MS]]);
      }
    }
    for (const o of outings) {
      for (const [a, b] of links.get(o.worker) ?? []) expect(Math.max(0, o.t0) < Math.min(b, D) && a < Math.min(D, o.tSat), `${o.worker} ${o.id}`).toBe(false);
    }
  });

  it("has three to five away on every floor at every moment, and never two starting to get up together", () => {
    for (const f of FLOORS) {
      const on = outings.filter((o) => o.floor === f);
      for (const t of times(D)) {
        const n = on.filter((o) => awayAt(o, t)).length;
        expect(n, `floor ${f} at ${t}`).toBeLessThanOrEqual(OFFICE_LIFE.maxAwayPerFloor);
        expect(n, `floor ${f} at ${t}`).toBeGreaterThanOrEqual(3);
      }
      const starts = on.flatMap((o) => [o.t0, o.tUp]).filter((t) => Number.isFinite(t) && t >= 0 && t <= D).sort((a, b) => a - b);
      for (let i = 1; i < starts.length; i++) expect(starts[i] - starts[i - 1], `floor ${f} at ${starts[i]}`).toBeGreaterThanOrEqual(OFFICE_LIFE.staggerS * rate - 1);
    }
  });

  it("keeps the café and the collaboration tables of every floor taken at every moment", () => {
    for (const f of FLOORS) {
      const zones = new Set(laneGroups(spotsOn(f, floorBoxes(PEOPLE, DEPARTMENTS, f))).map((g) => g[0]).filter((s) => s.zone === "cafe" || s.zone === "collab").map((s) => s.zoneId!));
      expect(zones.size, `floor ${f}`).toBeGreaterThanOrEqual(1);
      for (const zone of zones) for (const t of times(D)) expect(outings.some((o) => o.spot?.zoneId === zone && presentAt(o, t)), `${zone} at ${t}`).toBe(true);
    }
    expect(outings.some((o) => o.spot?.zoneId === "f1-cafe")).toBe(true);
    expect(outings.some((o) => o.spot?.zoneId === "f0-collab")).toBe(true);
  });

  it("goes only to layout destinations: a stool, a stand table, a pantry counter or a display of the floor's plan, or a pod colleague's desk", () => {
    for (const o of outings) {
      if (o.host) {
        const host = BY_ID.get(o.host)!;
        const pod = (p: typeof host) => ("supervisorId" in p && p.supervisorId) || p.id;
        expect(pod(host), o.id).toBe(pod(BY_ID.get(o.worker)!));
        expect(VISIT_SPOTS.some(([x, z]) => { const s = fromSeat(host, x, z); return Math.hypot(s[0] - o.at[0], s[1] - o.at[1]) < 1e-6; }), o.id).toBe(true);
        continue;
      }
      const spot = o.spot!;
      expect(spotsOn(o.floor, floorBoxes(PEOPLE, DEPARTMENTS, o.floor)).find((s) => s.id === spot.id), o.id).toEqual(spot);
      const fixture = fixturesOn(o.floor)[Number(spot.fixture.split(":")[1])];
      expect(["collabTable", "standTable", "pantry", "display"], o.id).toContain(fixture.kind);
      if (spot.kind === "counter") expect("kind" in BY_ID.get(o.worker)!, `${o.id}: a coffee is a person's`).toBe(false);
    }
  });

  it("walks the floor's own aisles: through no desk, wall or fixture, on the walker's floor and side of the section line", () => {
    for (const o of outings) {
      const floor = floorOfSeat(BY_ID.get(o.worker)!);
      expect(o.floor, o.id).toBe(floor);
      if (o.spot) expect(o.spot.floor, o.id).toBe(floor);
      const side = sideOf(floor, BY_ID.get(o.worker)!.workstation.position[2]);
      const boxes = floorBoxes(PEOPLE, DEPARTMENTS, floor);
      for (let s = 0; s <= o.out.length; s += 0.2) {
        const p = routePoint(o.out, s);
        expect(blockedAt(p.x, p.z, boxes, BODY_RADIUS - 0.05), `${o.id} at ${s.toFixed(1)} m`).toBe(false);
        expect(sideOf(floor, p.z), `${o.id} at ${s.toFixed(1)} m`).toBe(side);
      }
      expect(o.out.length, o.id).toBeLessThanOrEqual(OFFICE_LIFE.maxWalkM);
    }
  });

  it("never brings anyone within shoulder room of anyone else up and about: office life, the mission's walkers, the lobby's visitors", () => {
    const missionIds = [...new Set([...schedule.encounters.flatMap((e) => [e.from, e.to]), ...schedule.visits.map((v) => v.worker), ...schedule.approvals.map((a) => a.worker)])];
    const ground = PEOPLE.filter((p) => floorOfSeat(p) === 0);
    for (const t of times(D)) {
      const up: { who: string; floor: FloorIndex; x: number; z: number }[] = [];
      for (const o of outings) {
        if (!awayAt(o, t)) continue;
        const p = lifePose(life, o.worker, t)!;
        up.push({ who: o.worker, floor: o.floor, x: p.x, z: p.z });
      }
      for (const id of missionIds) {
        const p = BY_ID.get(id);
        if (!p) continue;
        const pose = poseAt(schedule, id, t);
        if (pose.stand > 0.05) up.push({ who: id, floor: floorOfSeat(p), x: pose.x, z: pose.z });
      }
      for (const f of lobbyAt(m, t).visitors) { const p = visitorPose(f, lobbyRoutes(f.visit, ground, DEPARTMENTS)); up.push({ who: f.visit.id, floor: 0, x: p.x, z: p.z }); }
      const mine = new Set(outings.filter((o) => awayAt(o, t)).map((o) => o.worker));
      for (let i = 0; i < up.length; i++) {
        for (let j = i + 1; j < up.length; j++) {
          const a = up[i];
          const b = up[j];
          if (a.floor !== b.floor || (!mine.has(a.who) && !mine.has(b.who))) continue;
          expect(Math.hypot(a.x - b.x, a.z - b.z), `${a.who} and ${b.who} at ${t}`).toBeGreaterThanOrEqual(CLEAR_M - 1e-6);
        }
      }
    }
  });

  it("moves calmly: a walking pace eased in and out, facing the way, and nothing that jumps from one frame to the next", () => {
    const frame = rate / 30;
    let walking = 0;
    let offCourse = 0;
    for (const o of outings) {
      const pace = o.pace;
      for (const [a, b] of transits(o)) {
        let prev = lifePose(life, o.worker, a)!;
        for (let t = a + frame; t < b; t += frame) {
          const p = lifePose(life, o.worker, t)!;
          const step = Math.hypot(p.x - prev.x, p.z - prev.z);
          expect(step, `${o.id} at ${t}: ${step.toFixed(3)} m in a frame`).toBeLessThanOrEqual((pace / 30) * 1.03 + 1e-3);
          expect(Math.abs(Math.atan2(Math.sin(p.yaw - prev.yaw), Math.cos(p.yaw - prev.yaw))), `${o.id} at ${t}: a turn`).toBeLessThan(0.3);
          expect(Math.abs(p.stand - prev.stand), `${o.id} at ${t}: stand`).toBeLessThanOrEqual(1.5 / (STAND_S * 30) + 1e-6);
          if (p.activity === "walking" && prev.activity === "walking" && step > (pace / 30) * 0.5) {
            // Facing is taken over the 0.7 m round the walker (outing.ts facingAt), so a corner is turned through, not
            // snapped round: at a pace, never sideways, and on course nearly all the way. (Easing into a stool's place, the
            // last few centimetres may be a slow side step.)
            const off = Math.abs(Math.atan2(Math.sin(p.yaw - Math.atan2(p.x - prev.x, p.z - prev.z)), Math.cos(p.yaw - Math.atan2(p.x - prev.x, p.z - prev.z))));
            expect(off, `${o.id} at ${t}: faces the way`).toBeLessThan(Math.PI / 2 - 0.2);
            walking++;
            if (off > 0.35) offCourse++;
          }
          prev = p;
        }
      }
      // Eased: the first and the last tenth of a second of a walk go at under a third of the pace.
      if (Number.isFinite(o.tStand) && o.out.length > 2) {
        const p0 = lifePose(life, o.worker, o.tStand)!;
        const p1 = lifePose(life, o.worker, o.tStand + rate * 0.1)!;
        expect(Math.hypot(p1.x - p0.x, p1.z - p0.z) / 0.1, o.id).toBeLessThan(pace / 3);
        const q0 = lifePose(life, o.worker, o.tArrive - rate * 0.1)!;
        const q1 = lifePose(life, o.worker, o.tArrive - 1)!;
        expect(Math.hypot(q1.x - q0.x, q1.z - q0.z) / 0.1, o.id).toBeLessThan(pace / 3);
      }
    }
    expect(walking).toBeGreaterThan(1000);
    expect(offCourse / walking, "share of walking frames more than 20° off the way").toBeLessThan(0.05);
  });

  it("sits down onto a stool and gets up from it, and is seated at the desk before getting up and after coming back", () => {
    for (const o of outings) {
      if (Number.isFinite(o.t0)) expect(lifePose(life, o.worker, o.t0)!.stand, o.id).toBeCloseTo(0, 3);
      if (Number.isFinite(o.tSat)) expect(lifePose(life, o.worker, o.tSat - 1)!.stand, o.id).toBeLessThan(0.01);
      const mid = Number.isFinite(o.tSettled) ? (o.tSettled + Math.min(o.tUp, D)) / 2 : Math.min(o.tUp, D) / 2;
      const p = lifePose(life, o.worker, mid)!;
      expect([p.x, p.z], o.id).toEqual(o.at);
      expect(p.stand, o.id).toBe(o.sit ? 0 : 1);
      if (o.sit) expect(p.activity, o.id).toBe("desk");
      // On the stool's own height, so the hips sit on its cushion (humanRigStanding.ts seatLift); a coffee only at a counter.
      expect(p.seatY, o.id).toBe(o.sit ? STOOL_SEAT_Y : undefined);
      expect(p.mug ?? false, o.id).toBe(o.purpose === "coffee");
    }
  });

  it("is on the stool's height only while on the stool, and back on a desk chair's at the desk", () => {
    const bad: string[] = [];
    for (const o of outings) for (const t of times(D, 250)) {
      const p = lifePose(life, o.worker, t);
      if (!p || !awayAt(o, t)) continue;
      const onStool = o.sit && t >= o.tArrive + o.turnInMs && t < o.tUp + o.sitMs;
      if ((p.seatY !== undefined) !== onStool) bad.push(`${o.id} at ${t}: seatY ${p.seatY} ${onStool ? "on" : "off"} the stool`);
    }
    expect(bad).toEqual([]);
  });

  it("has a visited colleague stay at their desk, turned to the visitor, and away nowhere else then", () => {
    for (const o of outings.filter((x) => x.host)) {
      const mid = (o.tSettled + Math.min(o.tUp, D)) / 2;
      const p = lifePose(life, o.host!, mid)!;
      const seat = BY_ID.get(o.host!)!.workstation.position;
      expect([p.x, p.z, p.stand], o.id).toEqual([seat[0], seat[2], 0]);
      expect(Math.hypot(p.look![0] - o.at[0], p.look![1] - o.at[1]), o.id).toBeLessThan(1e-9);
      expect(outings.some((x) => x.worker === o.host && x.t0 < o.tUp && o.tArrive < x.tSat), o.id).toBe(false);
    }
  });

  it("stands still at the mission's start and end: nobody is walking, getting up or sitting down then", () => {
    for (const o of outings) for (const t of [0, D]) if (awayAt(o, t)) expect(presentAt(o, t), `${o.id} at ${t}`).toBe(true);
  });
});

describe("only in Demo Mode, and feeding no number", () => {
  const s0 = useStore.getState();
  const plan = PLANS.find((p) => p.m.id === s0.missionId)!;
  const o = plan.outings.find((x) => Number.isFinite(x.tStand) && x.tStand > 0)!;
  const t = (o.tStand + o.tArrive) / 2;

  afterEach(() => useStore.setState({ mode: "demo", reducedMotion: s0.reducedMotion, tMs: 0 }));

  it("walks someone across the floor in Demo Mode, and nobody in Live Mode, with reduced motion or in a quiet office", () => {
    useStore.setState({ mode: "demo", reducedMotion: false, tMs: t });
    const demo = poseNow(useStore.getState(), o.worker);
    expect(demo?.activity).toBe("walking");
    expect(scheduleOf(useStore.getState())).not.toBeNull();
    LIFE.quiet = true;
    expect(lifePoseNow(useStore.getState(), scheduleOf(useStore.getState())!, o.worker)).toBeNull();
    expect(poseNow(useStore.getState(), o.worker)?.activity).toBe("desk");
    LIFE.quiet = false;
    useStore.setState({ reducedMotion: true });
    expect(lifePoseNow(useStore.getState(), scheduleOf(useStore.getState())!, o.worker)).toBeNull();
    useStore.setState({ reducedMotion: false });
    useStore.getState().setMode("live");
    const live = useStore.getState();
    expect(officeLifeOf(live, plan.schedule)).toBeNull();
    expect(lifePoseNow(live, plan.schedule, o.worker)).toBeNull();
    expect(poseNow(live, o.worker)).toBeNull();
  });

  it("is read by nothing that computes the feed, a KPI, tokens, cost or value: only the scene's poses import it", () => {
    const root = join(__dirname, "..", "..");
    const files = (dir: string): string[] => readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? files(join(dir, e.name)) : /\.(ts|tsx)$/.test(e.name) ? [join(dir, e.name)] : []));
    const importers = files(root)
      .filter((f) => !f.includes(`${join("scene", "officeLife")}`) && !/\.test\.tsx?$/.test(f))
      .filter((f) => /from\s+["'][^"']*officeLife[^"']*["']/.test(readFileSync(f, "utf8")))
      .map((f) => f.slice(root.length + 1).split("\\").join("/"));
    expect(importers.sort()).toEqual(["scene/encounters.ts", "scene/life/index.tsx"]);
  });
});
