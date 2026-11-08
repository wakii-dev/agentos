/**
 * People in the glass meeting rooms (R3 DENSITY, owner: "nhìn 1 lượt 3 tầng thấy cty trống nhiều"): while a mission runs,
 * colleagues from the floors' other teams meet in the rooms of the plan (scene/building/zones.ts, the back-centre rooms of
 * floors 1 and 2). Demo Mode only, illustrative: a seat at a table, no name, no role beyond "colleague", not a person of the
 * roster and never in a KPI, a pod or a mission step. Live has none of it.
 *
 *   meetingsOf(mission, rooms)    the meetings of the mission, a pure function of its id and duration (memoised per mission)
 *   meetingsAt(mission, rooms, t) the ones in session at mission time `t`
 *
 * A room holds two sessions in the mission's length, staggered by the room's hash so the floors are never all in session at
 * once and never all empty; each session seats 3 to 5 colleagues in the room's seats, clustered from one end of the table.
 * The same mission and the same room always give the same meeting, so replay, scrubbing and reset show the same rooms.
 */
import type { AvatarLook, Mission } from "@/domain/types";
import { hashOf } from "./rosterCast";

/** A room that can host a meeting: its id (the zone's, or "f<floor>-back") and how many seats its table has. */
export interface MeetingRoom { id: string; seats: number }

export interface Attendee { id: string; look: AvatarLook; seat: number }
export interface Meeting { roomId: string; from: number; to: number; attendees: Attendee[] }

const SKIN = ["#e8b89a", "#d9a584", "#c98f6c", "#e3b48e", "#f0c7a6", "#d6a681", "#f2cdb0", "#deb08c"];
const HAIR = ["#1b1b1b", "#2a1d14", "#111111", "#3b2a1a", "#2c1a10", "#201612"];
const OUTFIT = ["#2f3b5c", "#3a4b7a", "#39424f", "#4a3b52", "#3d4560", "#3b4a45", "#5a4a3a", "#333a4a"];

/** Seats taken first: from one end, alternating sides, so a small meeting sits together at the table. */
const SEAT_ORDER = [0, 4, 1, 5, 2, 6, 3, 7] as const;

/** Share of the mission before the first session starts (a room's hash picks within the range), the length of a session and the gap between the two: the second ends by 94 % of the mission at the latest. */
const FIRST_START = [0.02, 0.2] as const;
const SESSION = 0.32;
const GAP = 0.1;

const memo = new Map<string, readonly Meeting[]>();

function lookOf(seed: number): AvatarLook {
  return {
    skin: SKIN[seed % SKIN.length], hair: HAIR[(seed >>> 4) % HAIR.length], outfit: OUTFIT[(seed >>> 8) % OUTFIT.length],
    accent: "#cbd5e1", build: (seed >>> 12) % 2 === 0 ? "a" : "b", ...((seed >>> 13) % 4 === 0 ? { glasses: true } : {}),
  };
}

export function meetingsOf(mission: Pick<Mission, "id" | "durationMs">, rooms: readonly MeetingRoom[]): readonly Meeting[] {
  const key = `${mission.id}|${mission.durationMs}|${rooms.map((r) => `${r.id}:${r.seats}`).join(",")}`;
  const hit = memo.get(key);
  if (hit) return hit;
  const out: Meeting[] = [];
  for (const room of rooms) {
    const h = hashOf(`${mission.id}|${room.id}`);
    const start = FIRST_START[0] + ((h % 1000) / 1000) * (FIRST_START[1] - FIRST_START[0]);
    for (let k = 0; k < 2; k++) {
      const from = Math.round(mission.durationMs * (start + k * (SESSION + GAP)));
      const to = Math.round(mission.durationMs * (start + k * (SESSION + GAP) + SESSION));
      const n = Math.min(room.seats, 3 + ((h >>> (6 + 3 * k)) % 3));
      const attendees = Array.from({ length: n }, (_, i): Attendee => {
        const seed = hashOf(`${mission.id}|${room.id}|${k}|${i}`);
        return { id: `meet:${mission.id}:${room.id}:${k}:${i}`, look: lookOf(seed), seat: SEAT_ORDER[i] % room.seats };
      });
      out.push({ roomId: room.id, from, to, attendees });
    }
  }
  memo.set(key, out);
  return out;
}

export function meetingsAt(mission: Pick<Mission, "id" | "durationMs">, rooms: readonly MeetingRoom[], tMs: number): Meeting[] {
  return meetingsOf(mission, rooms).filter((m) => tMs >= m.from && tMs < m.to);
}
