/**
 * People in the glass meeting rooms (R3 DENSITY, owner: "nhìn 1 lượt 3 tầng thấy cty trống nhiều"): colleagues from the
 * floors' other teams meet in the rooms of the plan (scene/building/zones.ts, the back-centre rooms of floors 1 and 2) all
 * through the mission, including the idle office before it starts and after it ends. Demo Mode only, illustrative: a seat
 * at a table, no name, no role beyond "colleague", not a person of the roster and never in a KPI, a pod or a mission step.
 * Live has none of it.
 *
 *   meetingsOf(mission, rooms)    the meetings of the mission, a pure function of its id and duration (memoised per mission)
 *   meetingsAt(mission, rooms, t) the ones in session at mission time `t`
 *
 * Every room runs the same cycle, a session then a break (SESSION, BREAK: shares of the mission), from before the mission
 * starts to past its end, so t = 0 (the idle office) and t = durationMs (the finished one) find rooms in session. The rooms
 * of one floor (their ids share the "f<floor>-" prefix) split the cycle evenly between them: a floor's two rooms take turns,
 * one starting as the other ends, so the floor always has exactly one in session (and the scene draws no more seated
 * colleagues than that needs). Each floor's cycle starts a golden-ratio step after the previous floor's (plus a shift
 * seeded by the mission), so rooms without a floor prefix still spread over the cycle. Each session seats 3 to 5
 * colleagues in the room's seats, clustered from one end of the table. The same mission and the same rooms always give the
 * same meetings, so replay, scrubbing and reset show the same rooms.
 */
import type { AvatarLook, Mission } from "@/domain/types";
import { hashOf } from "./rosterCast";

/** A room that can host a meeting: its id (the zone's, or "f<floor>-back"; the "f<floor>-" prefix groups a floor's rooms) and how many seats its table has. */
export interface MeetingRoom { id: string; seats: number }

export interface Attendee { id: string; look: AvatarLook; seat: number }
export interface Meeting { roomId: string; from: number; to: number; attendees: Attendee[] }

const SKIN = ["#e8b89a", "#d9a584", "#c98f6c", "#e3b48e", "#f0c7a6", "#d6a681", "#f2cdb0", "#deb08c"];
const HAIR = ["#1b1b1b", "#2a1d14", "#111111", "#3b2a1a", "#2c1a10", "#201612"];
const OUTFIT = ["#2f3b5c", "#3a4b7a", "#39424f", "#4a3b52", "#3d4560", "#3b4a45", "#5a4a3a", "#333a4a"];

/** Seats taken first: from one end, alternating sides, so a small meeting sits together at the table. */
const SEAT_ORDER = [0, 4, 1, 5, 2, 6, 3, 7] as const;

/** One session and the break after it, as shares of the mission: a room is in session half the time. */
const SESSION = 0.3;
const BREAK = 0.3;
const CYCLE = SESSION + BREAK;
/** The golden ratio's fractional part: k steps of it fall into k evenly spread places on the cycle. */
const STAGGER = 0.6180339887;

/** Rooms of one floor share their id's "f<floor>-" prefix (MeetingRoom.id); a room without one is a group of its own. */
const groupOf = (room: MeetingRoom): string => /^f\d+-/.exec(room.id)?.[0] ?? room.id;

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
  const D = mission.durationMs;
  const shift = (hashOf(`${mission.id}|meetings`) % 1000) / 1000;
  const groups = [...new Set(rooms.map(groupOf))];
  rooms.forEach((room) => {
    const h = hashOf(`${mission.id}|${room.id}`);
    const g = groupOf(room);
    const mates = rooms.filter((x) => groupOf(x) === g);
    // Where in its cycle the room is at t = 0, as a share of the cycle: the cycle began that long before the mission did.
    const phase = (shift + groups.indexOf(g) * STAGGER + mates.indexOf(room) / mates.length) % 1;
    for (let k = 0; ; k++) {
      const start = (k - phase) * CYCLE;
      if (start * D >= D) break;
      if ((start + SESSION) * D <= 0) continue;
      const from = Math.max(0, Math.round(start * D));
      const to = Math.round((start + SESSION) * D);
      const n = Math.min(room.seats, 3 + ((h >>> (6 + 3 * (k % 8))) % 3));
      const attendees = Array.from({ length: n }, (_, i): Attendee => {
        const seed = hashOf(`${mission.id}|${room.id}|${k}|${i}`);
        return { id: `meet:${mission.id}:${room.id}:${k}:${i}`, look: lookOf(seed), seat: SEAT_ORDER[i] % room.seats };
      });
      out.push({ roomId: room.id, from, to, attendees });
    }
  });
  memo.set(key, out);
  return out;
}

export function meetingsAt(mission: Pick<Mission, "id" | "durationMs">, rooms: readonly MeetingRoom[], tMs: number): Meeting[] {
  return meetingsOf(mission, rooms).filter((m) => tMs >= m.from && tMs < m.to);
}
