/**
 * The seats of the meeting rooms (building/meetingRooms.ts): each one on a chair the room really has, facing its table.
 */
import { describe, expect, it } from "vitest";
import { MEETING_ROOM } from "@/engine/presets";
import { fixtureRect, fixturesOn } from "./plan";
import { MEETING_ROOMS, MEETING_SPOTS } from "./meetingRooms";

describe("the meeting rooms", () => {
  it("are the plan's glass rooms and the back-centre room of floors 1 and 2, each with eight seats", () => {
    const glass = MEETING_SPOTS.filter((s) => !s.id.endsWith("-back"));
    expect(glass.map((s) => s.id).sort()).toEqual(["f0-hub-l", "f0-hub-r", "f1-hub", "f2-boardroom"]);
    expect(MEETING_SPOTS.filter((s) => s.id.endsWith("-back")).map((s) => s.floor).sort()).toEqual([1, 2]);
    for (const s of MEETING_SPOTS) {
      expect(s.seatAt, s.id).toHaveLength(8);
      expect(s.seats).toBe(8);
    }
    expect(MEETING_ROOMS).toHaveLength(MEETING_SPOTS.length);
  });

  it("put every seat inside its room's footprint, 0.8 m or more from the next seat", () => {
    for (const s of MEETING_SPOTS) {
      const room = s.id.endsWith("-back")
        ? { minX: MEETING_ROOM.x - MEETING_ROOM.w / 2, maxX: MEETING_ROOM.x + MEETING_ROOM.w / 2, minZ: MEETING_ROOM.z - MEETING_ROOM.d / 2, maxZ: MEETING_ROOM.z + MEETING_ROOM.d / 2 }
        : fixtureRect(fixturesOn(s.floor).filter((f) => f.kind === "glassRoom").sort((a, b) => Math.hypot(a.x - s.seatAt[0].x, a.z - s.seatAt[0].z) - Math.hypot(b.x - s.seatAt[0].x, b.z - s.seatAt[0].z))[0]);
      for (const p of s.seatAt) expect(p.x > room.minX && p.x < room.maxX && p.z > room.minZ && p.z < room.maxZ, `${s.id} seat ${p.x.toFixed(1)},${p.z.toFixed(1)}`).toBe(true);
      for (let i = 0; i < s.seatAt.length; i++) for (let j = i + 1; j < s.seatAt.length; j++) {
        expect(Math.hypot(s.seatAt[i].x - s.seatAt[j].x, s.seatAt[i].z - s.seatAt[j].z), `${s.id} ${i}/${j}`).toBeGreaterThan(0.8);
      }
    }
  });

  it("face the table: the room's centre is ahead of every seat", () => {
    for (const s of MEETING_SPOTS) {
      const cx = s.seatAt.reduce((a, p) => a + p.x, 0) / s.seatAt.length;
      const cz = s.seatAt.reduce((a, p) => a + p.z, 0) / s.seatAt.length;
      for (const p of s.seatAt) expect((cx - p.x) * Math.sin(p.yaw) + (cz - p.z) * Math.cos(p.yaw), `${s.id}`).toBeGreaterThan(0);
    }
  });
});
