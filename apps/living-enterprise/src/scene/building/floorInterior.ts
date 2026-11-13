/**
 * Everything static on one floor that is not architecture or a desk, as merged geometry in the floor's
 * local space (building/batch.ts): the plan's fixtures (plan.ts FIXTURES) built as premium pieces
 * (pieces/furniture.ts), the meeting room (floors 1 and 2), reception and lobby lounges (ground floor),
 * the lift lobby, and each department zone's credenza and corner lounge where the data leaves room
 * (floorplan.ts credenzaAt, loungeSpot). One draw call per finish for the whole floor. Walk mode and the
 * walking routes collide with the same footprints (plan.ts staticObstacles, floorplan.floorObstacles).
 * A cut floor (the tower in section) keeps what stands behind the section line. Pure.
 */
import type { Department } from "@/domain/types";
import { MEETING_ROOM } from "@/engine/presets";
import type { FloorIndex } from "@/engine/levels";
import { credenzaAt, floorOfDepartment, loungeSpot, type Seated } from "../floorplan";
import { Batch, pieceAt, type Geometries } from "./batch";
import { BUILD } from "./pieces/catalog";
import { zoneRug } from "./pieces/workplace";
import { zonesOn } from "./zones";
import { credenza, liftLobby, lobbyLounges, meetingRoom, reception, zoneLounge } from "./pieces/rooms";
import { fixturesOn, LIFT, SECTION_Z } from "./plan";

/** Floors with the glass meeting room at the back centre (plan.ts BACK_CENTRE; the ground floor has the brand wall there). */
export const ROOM_FLOORS: readonly FloorIndex[] = [1, 2];

export function interiorGeometry(floor: FloorIndex, cut: boolean, people: readonly Seated[], departments: readonly Department[]): Geometries {
  const keep = (z: number) => !cut || z < SECTION_Z;
  const b = new Batch();
  zonesOn(floor).forEach((z) => { if (keep(z.z)) zoneRug(b, z); });
  fixturesOn(floor).forEach((f, i) => { if (keep(f.z)) BUILD[f.kind](pieceAt(b, f.x, f.z, f.ry), i); });
  if (ROOM_FLOORS.includes(floor) && keep(MEETING_ROOM.z)) meetingRoom(b);
  if (floor === 0) { reception(b); lobbyLounges(b); }
  if (keep(LIFT.minZ)) liftLobby(b, floor);
  departments.forEach((d, i) => {
    if (floorOfDepartment(d) !== floor || !keep(d.zone.z)) return;
    const c = credenzaAt(d, [...people]);
    if (c) credenza(pieceAt(b, c[0], c[1]));
    const l = loungeSpot(d, [...people]);
    if (l) zoneLounge(pieceAt(b, l[0], l[1]), i);
  });
  return b.build();
}
