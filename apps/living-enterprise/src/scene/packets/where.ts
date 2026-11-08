/**
 * Where a packet is in the world right now: its route (cached per floor and pair) plus its phase.
 * One answer for the packet layer, the follow camera and walk mode's "follow the packet", so the
 * camera tracks what is drawn. Between floors the route runs through the building's shaft.
 */
import { floorOf } from "@/engine/levels";
import type { AppState } from "@/engine/store";
import { keepsZ, type FloorView } from "../building/floorView";
import { obstaclesNow, obstaclesOn } from "../cameraShots";
import { findPerson, isHuman } from "../people";
import { packetPoint, packetRoute, type PacketRoute } from "./route";
import { blankPhase, packetPhase, type Packet, type PacketPhase } from "./timeline";

/** The route of a packet, or null when either end is not on the floor or a person sends it. */
export function routeOf(s: AppState, p: Packet): PacketRoute | null {
  const from = findPerson(s, p.link.from);
  const to = findPerson(s, p.link.to);
  if (!from || !to || isHuman(from)) return null;
  return packetRoute(from, to, obstaclesNow(s), (f) => obstaclesOn(s, f));
}

/**
 * Is a packet's light at world (y, z) drawn? Only over a floor the building draws in full, and on a
 * floor cut back along the section line only behind it (one rule with the people, the pods and the
 * furniture: building/floorView.ts). A shell floor below the one in view, a hidden floor above it or
 * the cut-away front of a floor in section shows none of its packets, in orbit as in walk mode.
 */
export function packetShownAt(view: FloorView, y: number, z: number): boolean {
  const f = floorOf(y);
  return view.show[f] === "full" && keepsZ(view, f, z);
}

const _phase: PacketPhase = blankPhase();

/** World position of a packet right now (written into `out`), or null when it cannot be placed. */
export function packetWorld(s: AppState, p: Packet, out: { x: number; y: number; z: number }): { x: number; y: number; z: number } | null {
  const route = routeOf(s, p);
  if (!route) return null;
  const ph = packetPhase(p.local, s.reducedMotion, _phase);
  return packetPoint(route, ph.u, ph.lift, ph.dock, out);
}
