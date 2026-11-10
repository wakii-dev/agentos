/**
 * The meeting rooms that hold people while a mission runs (demo/meetings.ts): the glass rooms of the hubs and the boardroom
 * (zones.ts) and the back-centre rooms of floors 1 and 2 (pieces/rooms.ts). One list for the scene, built from the same fixtures
 * the renderer draws, with the seats of each table in plan metres and the way each chair faces, so a colleague sits on a chair
 * the room really has. Pure.
 */
import { MEETING_ROOM } from "@/engine/presets";
import type { FloorIndex } from "@/engine/levels";
import type { MeetingRoom } from "@/demo/meetings";
import { turned } from "./instances";
import { ZONES, ZONE_FIXTURES } from "./zones";

export interface RoomSeat { x: number; z: number; yaw: number }
export interface MeetingSpot extends MeetingRoom { floor: FloorIndex; seatAt: readonly RoomSeat[] }

/** A figure's origin is this far behind the middle of the chair seat (the desk chair's seat stands 0.1 m ahead of it, workstation.ts). */
const BEHIND_M = 0.08;

/** The eight seats of a room whose table runs along x: `perSide` chairs on each long side, then the ends if `ends`. Local to the room, facing the table. */
function localSeats(perSide: number, pitch: number, offsetZ: number, endsX: number | null): RoomSeat[] {
  const xs = Array.from({ length: perSide }, (_, i) => (i - (perSide - 1) / 2) * pitch);
  const a = xs.map((x): RoomSeat => ({ x, z: -offsetZ, yaw: 0 }));
  const b = xs.map((x): RoomSeat => ({ x, z: offsetZ, yaw: Math.PI }));
  return endsX === null ? [...a, ...b] : [...a, { x: -endsX, z: 0, yaw: Math.PI / 2 }, ...b, { x: endsX, z: 0, yaw: -Math.PI / 2 }];
}

function place(room: { x: number; z: number; ry: number }, seats: readonly RoomSeat[]): RoomSeat[] {
  return seats.map((s) => {
    const yaw = s.yaw + room.ry;
    const [x, z] = turned(room.x, room.z, room.ry, s.x, s.z);
    return { x: x - Math.sin(yaw) * BEHIND_M, z: z - Math.cos(yaw) * BEHIND_M, yaw };
  });
}

/** glassRoom (pieces/workplace.ts): three chairs a side at 1 m, one at each end. */
const GLASS_ROOM_SEATS = localSeats(3, 1, 0.88, 1.85);
/** The back-centre room (pieces/rooms.ts meetingRoom): four chairs a side at 1.4 m. */
const BACK_ROOM_SEATS = localSeats(4, 1.4, 1.05, null);

export const MEETING_SPOTS: readonly MeetingSpot[] = [
  ...ZONES.filter((z) => z.kind === "hub" || z.kind === "boardroom").flatMap((z): MeetingSpot[] => {
    const room = ZONE_FIXTURES.find((f) => f.kind === "glassRoom" && f.floor === z.floor && Math.abs(f.x - z.x) < z.w / 2 && Math.abs(f.z - z.z) < z.d / 2);
    return room ? [{ id: z.id, floor: z.floor, seats: GLASS_ROOM_SEATS.length, seatAt: place(room, GLASS_ROOM_SEATS) }] : [];
  }),
  ...([1, 2] as const).map((floor): MeetingSpot => ({ id: `f${floor}-back`, floor, seats: BACK_ROOM_SEATS.length, seatAt: place({ x: MEETING_ROOM.x, z: MEETING_ROOM.z, ry: 0 }, BACK_ROOM_SEATS) })),
];

/** The rooms as `meetingsOf` wants them. */
export const MEETING_ROOMS: readonly MeetingRoom[] = MEETING_SPOTS.map(({ id, seats }) => ({ id, seats }));
