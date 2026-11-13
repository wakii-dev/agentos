/**
 * The office as walk mode sees it, read from the store each frame: the building's walkable, where each
 * colleague sits (and on which floor), the over-the-shoulder view of their monitor, the work packets
 * leaving them and where those packets are. The adapter between `WalkSession` (pure) and the scene.
 */
import type { Vec3 } from "@/domain/types";
import { floorOf, walkable } from "@/engine/levels";
import { PRESET_POSE } from "@/engine/presets";
import type { AppState } from "@/engine/store";
import { toWorld, workerAnchor } from "../anchors";
import { isAway } from "../cameraShots";
import { poseNow } from "../encounters";
import { seatedHeadZ } from "../figureProfile";
import { liveAnchor } from "../liveAnchor";
import { findPerson, peopleOf, type Person } from "../people";
import { DOCK_AT, packetsOf, type Packet } from "../packets/timeline";
import { packetWorld } from "../packets/where";
import type { Pose3 } from "./flight";
import type { Candidate } from "./interact";
import type { WalkWorld } from "./session";

/** Over the left shoulder of someone seated, seat-local metres: the monitor fills the view, their head at the edge. */
const SHOULDER: Vec3 = [-0.42, 1.48, -0.42];
/** A packet this close to docking no longer counts as leaving (G would follow it for a blink). */
const LEAVING_UNTIL = DOCK_AT - 0.05;

/** Someone with a place of their own: no monitor to look at, and the visitor stops in front of them. */
const hasOwnPlace = (p: Person) => "ownPlace" in p && p.ownPlace === true;
const floorOfPerson = (p: Person) => floorOf(p.workstation.position[1] ?? 0);

function packetByKey(s: AppState, key: string): Packet | undefined {
  return packetsOf(s).find((p) => p.key === key);
}

/** The work packet leaving `id` right now (mission handoffs first, then background work), if any. */
export function packetLeaving(s: AppState, id: string): Packet | null {
  for (const p of packetsOf(s)) if (p.link.from === id && p.local < LEAVING_UNTIL) return p;
  return null;
}

const _pt = { x: 0, y: 0, z: 0 };

export function walkWorld(s: AppState): WalkWorld {
  const overview = PRESET_POSE["executive-overview"];
  return {
    walkable: walkable(),
    reduced: s.reducedMotion,
    overview: { position: [...overview.position], target: [...overview.target] },
    desk(id) {
      const p = findPerson(s, id);
      if (!p) return null;
      return { workstation: p.workstation, floor: floorOfPerson(p), ...(hasOwnPlace(p) ? { frontHead: { y: liveAnchor(s, p).head[1] - (p.workstation.position[1] ?? 0), z: seatedHeadZ() } } : {}) };
    },
    screenPose(id): Pose3 | null {
      const p = findPerson(s, id);
      if (!p || hasOwnPlace(p)) return null;
      const pose = poseNow(s, p.id);
      if (pose && isAway(p, pose)) return null;
      return { position: toWorld(p, SHOULDER), target: workerAnchor(p).screen };
    },
    packetFrom: (id) => packetLeaving(s, id)?.key ?? null,
    packetAt(key, out) {
      const p = packetByKey(s, key);
      if (!p || p.local >= DOCK_AT || !packetWorld(s, p, _pt)) return false;
      out[0] = _pt.x; out[1] = _pt.y; out[2] = _pt.z;
      return true;
    },
    packetReceiver(key) {
      const to = key.split(">")[1]?.split("#")[0];
      return to || null;
    },
  };
}

/** Everyone on one floor, with where their head is right now (reticle targets). */
export function candidatesOn(s: AppState, floor: number, out: Candidate[] = []): Candidate[] {
  out.length = 0;
  for (const p of peopleOf(s)) {
    const f = floorOfPerson(p);
    if (f !== floor) continue;
    out.push({ id: p.id, head: liveAnchor(s, p).head, floor: f });
  }
  for (const p of s.namedPeople) if (floorOfPerson(p) === floor) out.push({ id: p.id, head: liveAnchor(s, p).head, floor });
  return out;
}

/** Whether someone is at their desk (F is offered then). */
export function atDesk(s: AppState, id: string): boolean {
  const p = findPerson(s, id);
  if (!p || hasOwnPlace(p)) return false;
  const pose = poseNow(s, p.id);
  return !pose || !isAway(p, pose);
}
