/**
 * Where the lobby's waiting visitors sit (density-2): the two outer cushions of every sofa of the lobby's waiting lounges
 * (building/zones.ts LOBBY_WAIT_SOFAS), from the same fixtures the renderer draws, so a visitor sits on a sofa the lobby really
 * has, facing the way it faces. Seats 2k and 2k + 1 share sofa k: neighbours who can talk. Plan metres, ground floor. Pure.
 */
import { turned } from "../building/instances";
import { LOBBY_WAIT_SOFAS } from "../building/zones";

export interface WaitSeat {
  x: number;
  z: number;
  /** Facing, as workstation.rotationY: the sofa's. */
  yaw: number;
  /** The seat of the sofa this one shares. */
  mate: number;
}

/** Outer cushions of the sofa (pieces/furniture.ts sofa: three cushions at −0.77, 0, 0.77 m). */
const CUSHION_X = 0.77;
/**
 * The figure's origin on the cushion. A desk chair's back stands 0.125 m behind the seated rig's origin (meetingRooms.ts: the
 * origin 0.08 m behind the seat's middle, the back's face 0.185 m behind it); the sofa's back cushions face forward at
 * −0.17 m, and its seat is half as deep again as a chair's, so the origin goes that far in front of them: back against the
 * cushions, not perched on the front edge (density-2 close-up review).
 */
const SEAT_Z = -0.17 + 0.125;
/** The sofa's cushion tops out 0.045 m under a desk chair's seat (0.46 against 0.505 m); lowered by part of that, so the feet stay on the floor. */
export const SOFA_DROP_M = 0.02;

export const LOBBY_WAIT_SEATS: readonly WaitSeat[] = LOBBY_WAIT_SOFAS.flatMap((s, k) => [-1, 1].map((side, i): WaitSeat => {
  const [x, z] = turned(s.x, s.z, s.ry, side * CUSHION_X, SEAT_Z);
  return { x, z, yaw: s.ry, mate: 2 * k + (1 - i) };
}));
