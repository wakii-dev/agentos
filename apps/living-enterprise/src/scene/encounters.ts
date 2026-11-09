/**
 * How colleagues, digital or human, actually hand work to each other in the office. In order of
 * preference: walking over to the colleague's desk; for a longer way, both getting up and meeting
 * in the aisle halfway; a video call only when the way is genuinely long or there is no time.
 * Instead of beams of light (owner's decision).
 *
 *   computeEncounters(mission, people, departments) → Schedule     chooses walk | meet | call | brief
 *   poseAt(schedule, personId, tMs, reducedMotion)  → WorkerPose   where they are and what they do (encounterPose.ts)
 *
 * poseAt is a PURE function of (schedule, tMs): no accumulated per-frame state, so scrubbing Time
 * Travel backward or forward at any speed lands on the identical pose. Durations are set in real
 * seconds at the default playback speed, so walking looks like walking at that speed.
 */
import type { Department, Mission } from "@/domain/types";
import { NAMED_POSES } from "@/demo/namedPeople";
import type { Message } from "@/i18n";
import { DEFAULT_SPEED, selectMission, type AppState } from "@/engine/store";
import { bestRoute, EXIT_SPOTS, floorObstacles, floorOfSeat, freeSpots, fromSeat, LAST_RESORT_SPOTS, routePoint, SIGN_OFF_POINT, sliceRoute, VISIT_SPOTS, type P2, type Route, type Seated, type Way } from "./floorplan";
import { STAND_S, TALK_S, CALL_S, LISTEN_LEAD_S, HAND_S, overlaps, paceOf, poseAt, type WorkerPose, type Leg, type Encounter, type ApprovalSpan, type ApprovalVisit, type ApproverSpan, type Failure, type Schedule } from "./encounterPose";
import { peopleOf } from "./people";
import { staysAtStation } from "./automation/station";
import { lifePoseNow } from "./officeLife";

export * from "./encounterPose";

const BRIEF_S = 2.5;
/** The approver needs a moment to read before the decision can land while the document is present. */
const MIN_REVIEW_S = 1.5;
/** The decision: the approver signs, then holds the page out, and the visitor takes it. */
const SIGN_S = 1.4;
/** Someone whose step fails is at their desk when it does, and stays to deal with it. */
const FAIL_BEFORE_S = 2;
const FAIL_REACT_S = 7;
/** Nobody crosses the whole floor for one page: beyond this, a video call. */
const CALL_BEYOND_M = 30;
/** Below this a meeting halfway would save nothing worth two people leaving their desks. */
const MEET_FROM_M = 8;
/** How far apart two people stand when they meet in an aisle. */
const MEET_GAP_M = 1.2;
/** A handoff often fires just before the sender's own step completes: they leave as soon as it does. */
const OWN_STEP_SLACK_MS = 8000;

/** A person's pod: a digital worker's lead, or a lead themselves (`supervisorId` absent). */
const podKey = (p: { id: string; supervisorId?: string }): string => p.supervisorId ?? p.id;

export function computeEncounters(mission: Mission, workers: Seated[], departments: Department[], speed: number = DEFAULT_SPEED): Schedule {
  const rate = 1000 * speed;
  const end = mission.durationMs;
  const byId = new Map(workers.map((w) => [w.id, w]));
  const stepOwner = new Map(mission.steps.map((s) => [s.id, s.workerId]));
  // Routes stay on one floor (Stage 6B, three floors): each floor steers round its own furniture, and
  // colleagues on different floors talk by call (a way between them is never planned).
  const boxesByFloor = new Map<number, ReturnType<typeof floorObstacles>>();
  const boxesOf = (p: Seated) => {
    const f = floorOfSeat(p);
    let b = boxesByFloor.get(f);
    if (!b) { b = floorObstacles(workers.filter((w) => floorOfSeat(w) === f), departments); boxesByFloor.set(f, b); }
    return b;
  };
  const standMs = STAND_S * rate;
  const leadMs = LISTEN_LEAD_S * rate;
  const talkMs = TALK_S * rate;
  const walkMs = (route: Route, walker: Seated) => (route.length / paceOf(walker)) * rate;

  // When each person's own work is running: they may not leave then.
  const busy = new Map<string, { a: number; b: number; stepId: string }[]>();
  const open = new Map<string, number>();
  const stepEnd = new Map<string, number>();
  const closeStep = (stepId: string, b: number) => {
    const w = stepOwner.get(stepId);
    if (!w) return;
    const list = busy.get(w) ?? [];
    list.push({ a: open.get(stepId) ?? b, b, stepId });
    busy.set(w, list);
    open.delete(stepId);
  };
  for (const e of mission.events) {
    if (e.type === "step.started") open.set(e.stepId, e.t);
    if (e.type === "step.completed") { stepEnd.set(e.stepId, e.t); closeStep(e.stepId, e.t); }
    if (e.type === "step.failed") { stepEnd.set(e.stepId, e.t); closeStep(e.stepId, e.t); }
    if (e.type === "step.retried") open.set(e.stepId, e.t);
  }
  for (const stepId of [...open.keys()]) closeStep(stepId, end);

  /** Time a person is committed to an encounter (away, hosting or on a call). */
  const engaged = new Map<string, [number, number][]>();
  const commit = (id: string, a: number, b: number) => { const l = engaged.get(id) ?? []; l.push([a, b]); l.sort((p, q) => p[0] - q[0]); engaged.set(id, l); };
  const free = (id: string, a: number, b: number) => !(engaged.get(id) ?? []).some(([x, y]) => overlaps(a, b, x, y));
  const freeFromAt = (id: string, a: number) => (engaged.get(id) ?? []).reduce((t, [x, y]) => (t >= x && t < y ? y : t), a);
  const atDesk = (id: string, a: number, b: number, except?: string) => !(busy.get(id) ?? []).some((s) => s.stepId !== except && overlaps(a, b, s.a, s.b));
  /** When someone can first get up: once out of any encounter, and past their own step if it is about to end. */
  const readyAt = (id: string, t: number) => {
    let at = freeFromAt(id, t);
    const own = (busy.get(id) ?? []).find((s) => at >= s.a && at < s.b);
    if (own && own.b - at <= OWN_STEP_SLACK_MS) at = freeFromAt(id, own.b);
    return at;
  };
  const leg = (way: Way, tArrive: number, tLeave: number, walker: Seated): Leg => {
    const walk = walkMs(way.route, walker);
    const tStand = tArrive - walk;
    const tBack = tLeave + walk;
    return { t0: tStand - standMs, tStand, tArrive, tBack, tSat: tBack + standMs, route: way.route, exit: way.exit, spot: way.spot };
  };

  // Booked before anything else: nobody plans an outing across the moment their own step fails.
  const failures: Failure[] = [];
  for (const e of mission.events) {
    if (e.type !== "step.failed") continue;
    const w = stepOwner.get(e.stepId);
    if (!w) continue;
    failures.push({ worker: w, t: e.t });
    commit(w, e.t - FAIL_BEFORE_S * rate, e.t + FAIL_REACT_S * rate);
  }

  const encounters: Encounter[] = [];
  const approvals: ApprovalSpan[] = [];
  const visits: ApprovalVisit[] = [];
  const approvers: ApproverSpan[] = [];
  const ways = new Map<string, Way | null>();
  const wayBetween = (a: Seated, b: Seated) => {
    const key = `${a.id}|${b.id}`;
    if (!ways.has(key)) {
      if (floorOfSeat(a) !== floorOfSeat(b)) { ways.set(key, null); return null; }
      const boxes = boxesOf(a);
      const exits = freeSpots(a, EXIT_SPOTS, boxes);
      ways.set(key, bestRoute(exits, freeSpots(b, VISIT_SPOTS, boxes), boxes) ?? bestRoute(exits, freeSpots(b, LAST_RESORT_SPOTS, boxes), boxes));
    }
    return ways.get(key) ?? null;
  };

  // Asking for sign-off is the step's own work, so it may leave the desk for it.
  const planApproval = (e: Extract<Mission["events"][number], { type: "approval.requested" }>) => {
    const w = byId.get(stepOwner.get(e.stepId) ?? "");
    const decided = mission.events.find((x) => x.type === "approval.decided" && x.stepId === e.stepId);
    if (!w || !decided || w.baseState === "OFFLINE") return;
    const approver = e.approverId ? byId.get(e.approverId) : undefined;
    // An automation worker asks from its chair (it never leaves it, automation/station.ts): the page reaches the approver
    // as a packet, no call, and it waits seated at its desk, its LEDs in the waiting colour (figureShaderLed.ts).
    const station = staysAtStation(w);
    if (approver && approver.baseState !== "OFFLINE") {
      const tSigned = decided.t + SIGN_S * rate;
      const signed = tSigned + HAND_S * rate;
      commit(approver.id, e.t, signed);
      approvers.push({ approver: approver.id, worker: w.id, t0: e.t, tDecided: decided.t, tSigned, t1: signed, byPacket: station });
      const way = station ? null : wayBetween(w, approver);
      if (way) {
        // Leave once anything already booked is over, a handover that has just landed for instance.
        let t0 = freeFromAt(w.id, e.t);
        for (let tries = 0; tries < 4; tries++) {
          const visit = leg(way, t0 + standMs + walkMs(way.route, w), signed, w);
          if (visit.tArrive > decided.t - MIN_REVIEW_S * rate || visit.tSat > end) break;
          const clash = (engaged.get(w.id) ?? []).find(([x, y]) => overlaps(t0, visit.tSat, x, y));
          if (!clash) {
            visits.push({ ...visit, worker: w.id, approver: approver.id, label: e.title, tDecided: decided.t, tHanded: signed });
            commit(w.id, t0, visit.tSat);
            return;
          }
          t0 = clash[1];
        }
      }
    }
    // Too far to walk there: waits beside the desk with the page. Not while hosting a visitor or on a
    // call that is already booked: the wait starts when those are over (or does not happen at all).
    // An automation worker stays in its chair to wait.
    if (station) return;
    const busyUntil = (engaged.get(w.id) ?? []).filter(([x, y]) => overlaps(e.t, decided.t + standMs, x, y)).reduce((t, [, y]) => Math.max(t, y), e.t);
    // A wait too short to get up for is not staged.
    if (decided.t - busyUntil < standMs * 2) return;
    const look: P2 = approver ? fromSeat(approver, 0, 0) : SIGN_OFF_POINT;
    approvals.push({ worker: w.id, t0: busyUntil, t1: decided.t, look, side: fromSeat(w, -1.0, -0.35), approver: approver?.id ?? null });
    commit(w.id, busyUntil, decided.t + standMs);
  };

  const planHandoff = (ev: Extract<Mission["events"][number], { type: "handoff" }>) => {
    const from = byId.get(ev.from);
    const to = byId.get(ev.to);
    if (!from || !to) return;
    const base = { from: ev.from, to: ev.to, stepId: ev.stepId, label: ev.label, t0: ev.t };
    if (from.baseState === "OFFLINE" || to.baseState === "OFFLINE") {
      encounters.push({ ...base, kind: "brief", t1: ev.t + BRIEF_S * rate });
      return;
    }
    // An automation worker never leaves its chair, nor is it visited or called: the work moves as a packet
    // the moment it is handed over, and whoever is at the other end turns to it.
    if (staysAtStation(from) || staysAtStation(to)) {
      deskToDesk(base, ev.t, "packet");
      return;
    }
    // The talk must begin while the colleague is still on what is being handed over; colleagues in
    // the same pod are a few steps apart, and always go over. (Stage 5: one zone can hold several pods
    // 10 m apart, so the pod, not the zone, is what "a few steps" means.)
    const sameZone = podKey(from) === podKey(to);
    const hostStep = stepOwner.get(ev.stepId) === ev.to ? stepEnd.get(ev.stepId) ?? end : end;
    const deadline = sameZone ? end : hostStep;
    const way = wayBetween(from, to);
    const ready = readyAt(ev.from, ev.t);

    if (way && (sameZone || way.route.length <= CALL_BEYOND_M)) {
      const walk = walkMs(way.route, from);
      // Something booked earlier (a call planned first, say) may take the first free minutes: then go
      // once it is over, while there is still time. Bounded; the deadline still decides.
      let goAt = ready;
      for (let tries = 0; tries < 4; tries++) {
        // Arrive once the colleague is free to look up, if they are in the middle of something.
        const earliest = goAt + standMs + walk;
        const tArrive = Math.max(earliest, freeFromAt(ev.to, earliest - leadMs) + leadMs);
        const visitor = leg(way, tArrive, tArrive + talkMs, from);
        if (tArrive > deadline || visitor.tSat > end) break;
        if (atDesk(ev.from, visitor.t0, visitor.tSat) && free(ev.from, visitor.t0, visitor.tSat) && free(ev.to, tArrive - leadMs, tArrive + talkMs)) {
          encounters.push({ ...base, ...visitor, kind: "walk", t0: visitor.t0, tTalkEnd: tArrive + talkMs });
          commit(ev.from, visitor.t0, visitor.tSat);
          commit(ev.to, tArrive - leadMs, tArrive + talkMs);
          return;
        }
        const clash = [...(engaged.get(ev.from) ?? []), ...(engaged.get(ev.to) ?? [])].filter(([x, y]) => overlaps(visitor.t0, visitor.tSat, x, y)).reduce((t, [, y]) => Math.max(t, y), goAt);
        if (clash <= goAt) break;
        goAt = readyAt(ev.from, clash);
      }
      // Too long for one to go there in time: both get up and meet halfway along the same route.
      if (way.route.length >= MEET_FROM_M) {
        const mid = way.route.length / 2;
        const toSpot = (s: number): P2 => { const p = routePoint(way.route, s); return [p.x, p.z]; };
        const vSpot = toSpot(mid - MEET_GAP_M / 2);
        const hSpot = toSpot(mid + MEET_GAP_M / 2);
        const hostBoxes = boxesOf(to);
        const hostWay = bestRoute(freeSpots(to, EXIT_SPOTS, hostBoxes), [hSpot], hostBoxes);
        if (hostWay) {
          const vRoute = sliceRoute(way.route, 0, mid - MEET_GAP_M / 2);
          const hostReady = readyAt(ev.to, ev.t);
          const meetAt = Math.max(ready + standMs + walkMs(vRoute, from), hostReady + standMs + walkMs(hostWay.route, to));
          const visitorLeg = leg({ route: vRoute, exit: way.exit, spot: vSpot }, meetAt, meetAt + talkMs, from);
          const hostLeg = leg(hostWay, meetAt, meetAt + talkMs, to);
          // The host's whole step must not vanish into the outing: back at the desk with work left to do.
          if (meetAt <= deadline && hostLeg.tSat <= hostStep && Math.max(visitorLeg.tSat, hostLeg.tSat) <= end
            && atDesk(ev.from, visitorLeg.t0, visitorLeg.tSat) && free(ev.from, visitorLeg.t0, visitorLeg.tSat)
            && atDesk(ev.to, hostLeg.t0, hostLeg.tSat, ev.stepId) && free(ev.to, hostLeg.t0, hostLeg.tSat)) {
            encounters.push({ ...base, kind: "meet", t0: Math.min(visitorLeg.t0, hostLeg.t0), tArrive: meetAt, tTalkEnd: meetAt + talkMs, visitor: visitorLeg, host: hostLeg });
            commit(ev.from, visitorLeg.t0, visitorLeg.tSat);
            commit(ev.to, hostLeg.t0, hostLeg.tSat);
            return;
          }
        }
      }
    }

    // A call about a step must begin while the colleague is still on that step: a call planned for
    // after it has ended (the sender was away at an approval, say) talks about finished work.
    const start = Math.max(freeFromAt(ev.from, ev.t), freeFromAt(ev.to, ev.t));
    const t1 = start + CALL_S * rate;
    if (t1 <= end && start + leadMs <= hostStep && free(ev.from, start, t1) && free(ev.to, start, t1)) {
      encounters.push({ ...base, kind: "call", t0: start, t1 });
      commit(ev.from, start, t1);
      commit(ev.to, start, t1);
    } else {
      // No time for a call before the colleague moves on: a word from the desk, as soon as both are
      // free if that is still in time, otherwise the moment the work is handed over.
      deskToDesk(base, start + leadMs <= hostStep ? start : ev.t, "brief");
    }
  };

  /** Said (or sent) from desk to desk, so both must be at them: one out on another errand, it happens when they are back. */
  const deskToDesk = (base: { from: string; to: string; stepId: string; label: Message; t0: number }, asked: number, kind: "brief" | "packet") => {
    let say = asked;
    const both = [base.from, base.to];
    for (let guard = 0; guard < 32 && !both.every((id) => free(id, say, say + BRIEF_S * rate)); guard++) {
      say = both.flatMap((id) => engaged.get(id) ?? []).filter(([x, y]) => overlaps(say, say + BRIEF_S * rate, x, y)).reduce((t, [, y]) => Math.max(t, y), say);
    }
    encounters.push({ ...base, kind, t0: say, t1: say + BRIEF_S * rate });
    // Booked like any other engagement, so no later walk or call takes either of them away mid-sentence.
    commit(base.from, say, say + BRIEF_S * rate);
    commit(base.to, say, say + BRIEF_S * rate);
  };

  // In the order they happen: whoever is asked first gets the person first. Except that a delivery
  // (work handed to someone who owns no step for it: a result brought to the person in charge) has
  // no deadline, so it yields to the handoffs that do: planned first, it took the sender's only
  // free minutes and left a step's handoff to be said after that step had ended.
  const planned = [...mission.events].sort((a, b) => a.t - b.t).filter((e) => e.type === "approval.requested" || e.type === "handoff");
  const delivery = (e: (typeof planned)[number]) => e.type === "handoff" && stepOwner.get(e.stepId) !== e.to;
  for (const e of [...planned.filter((e) => !delivery(e)), ...planned.filter(delivery)]) {
    if (e.type === "approval.requested") planApproval(e);
    if (e.type === "handoff") planHandoff(e);
  }

  const seats = new Map(workers.map((w) => [w.id, { x: w.workstation.position[0], z: w.workstation.position[2], yaw: w.workstation.rotationY, offline: w.baseState === "OFFLINE", station: staysAtStation(w) }]));
  return { encounters, approvals, visits, approvers, failures, reactMs: FAIL_REACT_S * rate, seats, rate };
}

const memo = new WeakMap<Mission, { workers: Seated[]; schedule: Schedule }>();

/** The schedule for what is on stage; null in Live Mode, where nobody is scripted. */
export function scheduleOf(s: AppState): Schedule | null {
  if (s.mode !== "demo") return null;
  const mission = selectMission(s);
  const hit = memo.get(mission);
  const people = peopleOf(s);
  if (hit && hit.workers === people) return hit.schedule;
  const schedule = computeEncounters(mission, people, s.departments);
  memo.set(mission, { workers: people, schedule });
  return schedule;
}

/**
 * The pose right now. Reads only (mission, tMs, reducedMotion) from the store. Free staff the mission does not need may be
 * away on office life (scene/officeLife, Demo only), which never touches anyone the schedule moves.
 */
export function poseNow(s: AppState, workerId: string): WorkerPose | null {
  const place = s.mode === "demo" ? NAMED_POSES.get(workerId) : undefined;
  if (place) return place;
  const schedule = scheduleOf(s);
  if (!schedule || !schedule.seats.has(workerId)) return null;
  return lifePoseNow(s, schedule, workerId) ?? poseAt(schedule, workerId, s.tMs, s.reducedMotion);
}
