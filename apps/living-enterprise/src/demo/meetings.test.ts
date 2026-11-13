/**
 * The colleagues in the glass meeting rooms (demo/meetings.ts): a pure function of the mission and the rooms, every room on
 * the same session-and-break cycle from before the mission starts to past its end, staggered so some rooms are always in
 * session and some never are, three to five seated colleagues a session, and the same answer every time.
 */
import { describe, expect, it } from "vitest";
import { DEMO_MISSIONS } from "./missions";
import { DEMO_HUMAN_BY_ID } from "./humans";
import { DEMO_WORKER_BY_ID } from "./workers";
import { meetingsAt, meetingsOf, type MeetingRoom } from "./meetings";

const ROOMS: MeetingRoom[] = [{ id: "a", seats: 8 }, { id: "b", seats: 8 }, { id: "c", seats: 8 }, { id: "d", seats: 8 }, { id: "e", seats: 8 }, { id: "f", seats: 8 }];

describe.each(DEMO_MISSIONS.map((m) => [m.id, m] as const))("meetings of %s", (_id, mission) => {
  const meetings = meetingsOf(mission, ROOMS);

  it("are memoised; a room's sessions are in order, apart, from t = 0 on, and each a session long (the first and last may be cut by the mission's ends)", () => {
    expect(meetingsOf(mission, ROOMS)).toBe(meetings);
    for (const room of ROOMS) {
      const mine = meetings.filter((m) => m.roomId === room.id);
      expect(mine.length, room.id).toBeGreaterThanOrEqual(2);
      expect(mine[0].from).toBeGreaterThanOrEqual(0);
      for (let i = 1; i < mine.length; i++) {
        expect(mine[i].from, room.id).toBeGreaterThan(mine[i - 1].to);
        expect(mine[i].from, room.id).toBeLessThan(mission.durationMs);
      }
      for (const m of mine.slice(1)) expect(m.to - m.from).toBeCloseTo(0.3 * mission.durationMs, -1);
    }
  });

  it("seat three to five colleagues on distinct seats of the room, none of them a person of the roster", () => {
    for (const m of meetings) {
      expect(m.attendees.length).toBeGreaterThanOrEqual(3);
      expect(m.attendees.length).toBeLessThanOrEqual(5);
      expect(new Set(m.attendees.map((a) => a.seat)).size).toBe(m.attendees.length);
      for (const a of m.attendees) {
        expect(a.seat).toBeLessThan(8);
        expect(DEMO_HUMAN_BY_ID[a.id] ?? DEMO_WORKER_BY_ID[a.id]).toBeUndefined();
      }
    }
    expect(new Set(meetings.flatMap((m) => m.attendees.map((a) => a.id))).size).toBe(meetings.flatMap((m) => m.attendees).length);
  });

  it("have some room in session and some room free at every moment, the idle office before the start and the finished one at the end included", () => {
    const bad: string[] = [];
    for (let i = 0; i <= 200; i++) {
      const t = Math.round((mission.durationMs * i) / 200);
      const n = meetingsAt(mission, ROOMS, t).length;
      if (n < 1 || n >= ROOMS.length) bad.push(`t = ${t}: ${n} in session`);
    }
    expect(bad).toEqual([]);
  });

  it("answer meetingsAt from the same list, and none outside a session", () => {
    const m = meetings.find((x) => x.from > 0)!;
    expect(meetingsAt(mission, ROOMS, m.from)).toContain(m);
    expect(meetingsAt(mission, ROOMS, m.to)).not.toContain(m);
    expect(meetingsAt(mission, ROOMS, -1)).toEqual([]);
  });
});

it("keeps exactly one room in session on every floor at every moment, with the scene's two rooms a floor", () => {
  const rooms: MeetingRoom[] = ["f0-hub-l", "f0-hub-r", "f1-hub", "f2-boardroom", "f1-back", "f2-back"].map((id) => ({ id, seats: 8 }));
  const bad: string[] = [];
  for (const mission of DEMO_MISSIONS) {
    for (let i = 0; i <= 200; i++) {
      const t = Math.round((mission.durationMs * i) / 200);
      const on = meetingsAt(mission, rooms, t).map((m) => m.roomId.slice(0, 3));
      for (const f of ["f0-", "f1-", "f2-"]) {
        const n = on.filter((x) => x === f).length;
        if (n !== 1) bad.push(`${mission.id} t = ${t}: ${n} rooms in session on ${f}`);
      }
    }
  }
  expect(bad).toEqual([]);
});

it("gives a different table to a different mission or room, and the same to the same", () => {
  const [a, b] = DEMO_MISSIONS;
  const first = meetingsOf(a, ROOMS).map((m) => `${m.roomId}${m.from}${m.attendees.length}`).join();
  expect(meetingsOf(a, ROOMS).map((m) => `${m.roomId}${m.from}${m.attendees.length}`).join()).toBe(first);
  expect(meetingsOf(b, ROOMS).map((m) => `${m.roomId}${m.from}${m.attendees.length}`).join()).not.toBe(first);
});
