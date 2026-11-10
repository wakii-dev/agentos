/**
 * Office life's policy (demo/officeLife.ts): who may never leave their desk, the seeds and the stays. The plan and the poses
 * are tested in src/scene/officeLife/officeLife.test.ts.
 */
import { describe, expect, it } from "vitest";
import { missionActorIds } from "@/engine/projection";
import { DEMO_MISSIONS } from "./missions";
import { DEMO_WORKERS } from "./workers";
import { DEMO_HUMANS } from "./humans";
import { FRONT_DESK, FRONT_DESK_ID, lobbyVisitsOf } from "./lobby";
import { lifeSeed, lifeUnit, mayLeave, OFFICE_LIFE, officeLifeBusy, stayOf } from "./officeLife";

describe.each(DEMO_MISSIONS.map((m) => [m.id, m] as const))("office life's busy set in %s", (_id, mission) => {
  const busy = officeLifeBusy(mission);

  it("holds everyone the mission references, the front desk, and the lobby's hosts and workers", () => {
    for (const id of missionActorIds(mission)) expect(busy.has(id), id).toBe(true);
    expect(busy.has(FRONT_DESK_ID)).toBe(true);
    for (const v of lobbyVisitsOf(mission)) {
      expect(busy.has(v.workerId), v.workerId).toBe(true);
      if (v.hostId) expect(busy.has(v.hostId), v.hostId).toBe(true);
    }
  });

  it("lets no busy, offline or automation worker and nobody at reception leave; leaves the rest free to", () => {
    for (const p of [...DEMO_WORKERS, ...DEMO_HUMANS, FRONT_DESK]) {
      const expected = !busy.has(p.id) && p.baseState !== "OFFLINE" && !("kind" in p && p.kind === "automation") && !("seatRole" in p && p.seatRole);
      expect(mayLeave(p, busy), p.id).toBe(expected);
    }
    expect(DEMO_WORKERS.some((w) => w.kind === "automation" && !busy.has(w.id) && w.baseState !== "OFFLINE")).toBe(true);
    expect([...DEMO_WORKERS, ...DEMO_HUMANS].filter((p) => mayLeave(p, busy)).length).toBeGreaterThan(30);
  });

  it("is the same set object on every call (memoised per mission)", () => {
    expect(officeLifeBusy(mission)).toBe(busy);
  });
});

describe("seeds and stays", () => {
  it("are a pure function of the mission id: the same id gives the same draws, another id others", () => {
    const a = lifeSeed("m_today");
    expect(lifeSeed("m_today")).toBe(a);
    expect(lifeSeed("m_hr")).not.toBe(a);
    const draws = Array.from({ length: 50 }, (_, n) => lifeUnit(a, n, 1));
    expect(Array.from({ length: 50 }, (_, n) => lifeUnit(a, n, 1))).toEqual(draws);
    for (const u of draws) expect(u >= 0 && u < 1).toBe(true);
    expect(new Set(draws.map((u) => u.toFixed(3))).size).toBeGreaterThan(40);
  });

  it("keeps every stay inside its range", () => {
    for (const kind of Object.keys(OFFICE_LIFE.stayS) as (keyof typeof OFFICE_LIFE.stayS)[]) {
      const [lo, hi] = OFFICE_LIFE.stayS[kind];
      for (let n = 0; n < 200; n++) {
        const s = stayOf(kind, lifeSeed("m_today"), n);
        expect(s >= lo && s <= hi, `${kind} ${s}`).toBe(true);
      }
    }
  });

  it("caps a floor at five away, and keeps three zones to start from", () => {
    expect(OFFICE_LIFE.maxAwayPerFloor).toBe(5);
    expect(OFFICE_LIFE.lanesPerFloor).toBe(3);
  });
});
