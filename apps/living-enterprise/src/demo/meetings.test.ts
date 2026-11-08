/**
 * The colleagues in the glass meeting rooms (demo/meetings.ts): a pure function of the mission and the rooms, two sessions a room
 * inside the mission, three to five seated colleagues each, rooms staggered, and the same answer every time.
 */
import { describe, expect, it } from "vitest";
import { DEMO_MISSIONS } from "./missions";
import { DEMO_HUMAN_BY_ID } from "./humans";
import { DEMO_WORKER_BY_ID } from "./workers";
import { meetingsAt, meetingsOf, type MeetingRoom } from "./meetings";

const ROOMS: MeetingRoom[] = [{ id: "a", seats: 8 }, { id: "b", seats: 8 }, { id: "c", seats: 8 }, { id: "d", seats: 8 }, { id: "e", seats: 8 }, { id: "f", seats: 8 }];

describe.each(DEMO_MISSIONS.map((m) => [m.id, m] as const))("meetings of %s", (_id, mission) => {
  const meetings = meetingsOf(mission, ROOMS);

  it("are memoised, two sessions a room, inside the mission and in order", () => {
    expect(meetingsOf(mission, ROOMS)).toBe(meetings);
    for (const room of ROOMS) {
      const mine = meetings.filter((m) => m.roomId === room.id);
      expect(mine).toHaveLength(2);
      expect(mine[0].from).toBeGreaterThanOrEqual(0);
      expect(mine[0].to).toBeLessThanOrEqual(mine[1].from);
      expect(mine[1].to).toBeLessThanOrEqual(mission.durationMs);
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

  it("keep some room in session for most of the mission, and are not all in session at every moment", () => {
    const counts: number[] = [];
    for (let t = 0; t < mission.durationMs; t += mission.durationMs / 50) counts.push(meetingsAt(mission, ROOMS, t).length);
    expect(Math.max(...counts)).toBeGreaterThanOrEqual(2);
    expect(Math.min(...counts)).toBeLessThan(ROOMS.length);
    expect(counts.filter((n) => n > 0).length).toBeGreaterThan(counts.length / 2);
  });

  it("answer meetingsAt from the same list, and none outside a session", () => {
    const m = meetings[0];
    expect(meetingsAt(mission, ROOMS, m.from)).toContain(m);
    expect(meetingsAt(mission, ROOMS, m.to)).not.toContain(m);
    expect(meetingsAt(mission, ROOMS, -1)).toEqual([]);
  });
});

it("gives a different table to a different mission or room, and the same to the same", () => {
  const [a, b] = DEMO_MISSIONS;
  const first = meetingsOf(a, ROOMS).map((m) => `${m.roomId}${m.from}${m.attendees.length}`).join();
  expect(meetingsOf(a, ROOMS).map((m) => `${m.roomId}${m.from}${m.attendees.length}`).join()).toBe(first);
  expect(meetingsOf(b, ROOMS).map((m) => `${m.roomId}${m.from}${m.attendees.length}`).join()).not.toBe(first);
});
