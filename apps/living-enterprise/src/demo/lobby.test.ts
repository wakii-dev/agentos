/**
 * The lobby (demo/lobby.ts, Gate 6B owner bar): a front-desk person at reception, and visitors on the
 * mission's clock who never crowd the desk, trace to a digital worker, and are out before the mission ends.
 */
import { describe, expect, it } from "vitest";
import { DEMO_MISSIONS } from "./missions";
import { DEMO_HUMANS, DEMO_HUMAN_BY_ID } from "./humans";
import { DEMO_WORKER_BY_ID } from "./workers";
import { DEMO_PODS } from "./pods";
import { FACING } from "./layout";
import { RECEPTION } from "@/scene/building/plan";
import { DEMO_LOBBY_STAFF, FRONT_DESK, FRONT_DESK_ID, FRONT_DESK_SEAT, LOBBY_MAX_ON_FLOOR, LOBBY_TIMING, WAIT_TIMING, lobbyAt, lobbyVisitsOf, lobbyWaitingAt, lobbyWaitsOf } from "./lobby";

const BANNED = /\bagents?\b|\bop-chains?\b|\barchetypes?\b|trợ lý/i;

describe("the front desk", () => {
  it("is a person at reception on the ground floor, facing the entrance like every desk", () => {
    expect(FRONT_DESK.workstation).toBe(FRONT_DESK_SEAT);
    const [x, y, z] = FRONT_DESK_SEAT.position;
    expect(y).toBe(0);
    expect(FRONT_DESK_SEAT.rotationY).toBe(FACING);
    // Behind the desk (toward the room), within arm's reach of it.
    expect(Math.abs(x - RECEPTION.x)).toBeLessThan(RECEPTION.w / 2);
    expect(z).toBeLessThan(RECEPTION.z);
    expect(RECEPTION.z - z).toBeLessThan(1.2);
  });

  it("leads no pod, is not one of the pod leads, and has a unique id", () => {
    expect(DEMO_LOBBY_STAFF).toEqual([FRONT_DESK]);
    expect(DEMO_HUMAN_BY_ID[FRONT_DESK_ID]).toBeUndefined();
    expect(DEMO_WORKER_BY_ID[FRONT_DESK_ID]).toBeUndefined();
    expect(DEMO_PODS.some((p) => p.headId === FRONT_DESK_ID || p.memberIds.includes(FRONT_DESK_ID))).toBe(false);
    expect(DEMO_HUMANS.map((h) => h.id)).not.toContain(FRONT_DESK_ID);
  });

  it("is named by role in both languages, with no banned word", () => {
    for (const m of [FRONT_DESK.role, FRONT_DESK.responsibility]) {
      expect(m.vi.length * m.en.length).toBeGreaterThan(0);
      expect(`${m.vi} ${m.en}`).not.toMatch(BANNED);
    }
    expect(FRONT_DESK.baseState).toBe("IDLE");
  });
});

describe.each(DEMO_MISSIONS.map((m) => [m.id, m] as const))("visits of %s", (_id, mission) => {
  const visits = lobbyVisitsOf(mission);

  it("are several, memoised, in arrival order, each with the marks in order and out before the end", () => {
    expect(visits.length).toBeGreaterThanOrEqual(5);
    expect(lobbyVisitsOf(mission)).toBe(visits);
    for (let i = 0; i < visits.length; i++) {
      const v = visits[i];
      const marks = [v.tEnter, v.tAtDesk, v.tLeaveDesk, v.tAtHost, v.tLeaveHost, v.tOut];
      for (let k = 1; k < marks.length; k++) expect(marks[k]).toBeGreaterThanOrEqual(marks[k - 1]);
      expect(v.tOut).toBeLessThanOrEqual(mission.durationMs - LOBBY_TIMING.marginMs);
      if (i > 0) expect(v.tEnter).toBeGreaterThan(visits[i - 1].tEnter);
    }
  });

  it("never put two visitors at the desk at once", () => {
    for (let i = 1; i < visits.length; i++) expect(visits[i].tAtDesk).toBeGreaterThanOrEqual(visits[i - 1].tLeaveDesk);
  });

  it("trace each visit to a digital worker of its department; papers go on to the Legal & Labour lead", () => {
    for (const v of visits) {
      expect(DEMO_WORKER_BY_ID[v.workerId]?.department, v.id).toBe(v.groupId);
      if (v.purpose === "papers") expect(v).toMatchObject({ hostId: "h_labour", groupId: "legal", visitor: "staff" });
      else expect(v).toMatchObject({ hostId: null, groupId: "fpt_shop", visitor: "customer", tAtHost: v.tLeaveDesk, tLeaveHost: v.tLeaveDesk });
      for (const m of [v.says, v.reply]) {
        expect(m.vi.length * m.en.length).toBeGreaterThan(0);
        expect(`${m.vi} ${m.en}`).not.toMatch(BANNED);
      }
    }
    expect(new Set(visits.map((v) => v.purpose)).size).toBe(3);
  });

  it("lobbyAt: at most 3 on the floor, phases follow the marks, the desk serves whoever is at it", () => {
    for (let t = 0; t <= mission.durationMs; t += 1_000) {
      const f = lobbyAt(mission, t);
      expect(f.visitors.length).toBeLessThanOrEqual(LOBBY_MAX_ON_FLOOR);
      const atDesk = f.visitors.filter((x) => x.phase === "at-desk");
      expect(atDesk.length).toBeLessThanOrEqual(1);
      expect(f.serving).toBe(atDesk[0]?.visit.id ?? null);
      for (const x of f.visitors) {
        expect(x.progress).toBeGreaterThanOrEqual(0);
        expect(x.progress).toBeLessThanOrEqual(1);
        if (x.visit.hostId === null) expect(["to-host", "with-host"]).not.toContain(x.phase);
      }
    }
    const v = visits.find((x) => x.purpose === "papers")!;
    expect(lobbyAt(mission, v.tEnter - 1).visitors.some((x) => x.visit.id === v.id)).toBe(false);
    const phase = (t: number) => lobbyAt(mission, t).visitors.find((x) => x.visit.id === v.id)?.phase;
    expect([phase(v.tEnter), phase(v.tAtDesk), phase(v.tLeaveDesk), phase(v.tAtHost), phase(v.tLeaveHost), phase(v.tOut)])
      .toEqual(["arriving", "at-desk", "to-host", "with-host", "leaving", undefined]);
    expect(lobbyAt(mission, v.tEnter).greeting).toBe(v.id);
    expect(lobbyAt(mission, Number.NaN)).toEqual({ visitors: [], serving: null, greeting: null });
  });
});

describe.each(DEMO_MISSIONS.map((m) => [m.id, m] as const))("visitors waiting on the lobby's sofas, %s (density-2)", (_id, mission) => {
  const SOFAS = 5;
  const waits = lobbyWaitsOf(mission, SOFAS);

  it("are memoised, deterministic, and each sits on a seat of its sofa for one stay", () => {
    expect(lobbyWaitsOf(mission, SOFAS)).toBe(waits);
    expect(lobbyWaitsOf({ ...mission }, SOFAS)).toEqual(waits);
    expect(new Set(waits.map((w) => w.id)).size).toBe(waits.length);
    for (const w of waits) {
      expect(w.seat).toBeGreaterThanOrEqual(0);
      expect(w.seat).toBeLessThan(2 * SOFAS);
      const stay = w.to - w.from;
      expect(stay).toBeGreaterThanOrEqual(WAIT_TIMING.stayMs - WAIT_TIMING.jitterMs);
      expect(stay).toBeLessThanOrEqual(WAIT_TIMING.stayMs + WAIT_TIMING.jitterMs);
    }
  });

  it("never seats two on one cushion, and a party of one is alone on its sofa", () => {
    for (let t = 0; t <= mission.durationMs; t += 1_000) {
      const now = lobbyWaitingAt(mission, SOFAS, t);
      expect(new Set(now.map((w) => w.seat)).size).toBe(now.length);
      for (const w of now) {
        const mate = now.find((x) => x.seat === (w.seat ^ 1));
        expect(!!mate, `${w.id} at ${t}`).toBe(!w.alone);
      }
    }
  });

  it("has people waiting at every moment, the idle office (t = 0) and the finished one included, and never every sofa taken", () => {
    let fewest = Infinity;
    for (let t = 0; t <= mission.durationMs; t += 1_000) {
      const now = lobbyWaitingAt(mission, SOFAS, t);
      fewest = Math.min(fewest, now.length);
      const sofasTaken = new Set(now.map((w) => w.seat >> 1)).size;
      expect(sofasTaken, `t ${t}`).toBeLessThan(SOFAS);
    }
    expect(fewest).toBeGreaterThanOrEqual(2);
    expect(lobbyWaitingAt(mission, SOFAS, 0).length).toBeGreaterThanOrEqual(3);
    expect(lobbyWaitingAt(mission, SOFAS, mission.durationMs).length).toBeGreaterThanOrEqual(2);
    // Before the start and after the end the lobby is as at those moments; no time, nobody.
    expect(lobbyWaitingAt(mission, SOFAS, -5_000)).toEqual(lobbyWaitingAt(mission, SOFAS, 0));
    expect(lobbyWaitingAt(mission, SOFAS, mission.durationMs + 60_000)).toEqual(lobbyWaitingAt(mission, SOFAS, mission.durationMs));
    expect(lobbyWaitingAt(mission, SOFAS, Number.NaN)).toEqual([]);
  });

  it("are illustrative only: nobody of the roster, no name", () => {
    for (const w of waits) {
      expect(DEMO_HUMAN_BY_ID[w.id]).toBeUndefined();
      expect(DEMO_WORKER_BY_ID[w.id]).toBeUndefined();
      expect(Object.keys(w).sort()).toEqual(["alone", "from", "id", "look", "seat", "to"]);
    }
  });
});
