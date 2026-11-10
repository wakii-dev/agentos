/**
 * The follow camera's lean towards a travelling packet (split out of CameraRig.tsx, size budget): the
 * two-shot of a handoff stays, its aim leans towards the packet a little ahead of it, as far as still
 * holds both heads inside the stage's safe area (cameraShots.framesHead). Between floors there is no
 * two-shot (followCamera frames the receiver), so nothing leans.
 */
import type { AppState } from "@/engine/store";
import { floorOf } from "@/engine/levels";
import type { Pose } from "./anchors";
import { framesHead, liveLens, type Lens } from "./cameraShots";
import { travellingPacket } from "./packets/timeline";
import { packetWorld } from "./packets/where";
import { findPerson } from "./people";
import { liveAnchor } from "./liveAnchor";

/** While a packet travels the aim leans up to this far (0..1) from the two-shot's centre towards the packet, less when that would lose an end. */
const PACKET_PULLS = [0.45, 0.3, 0.15];
/** Lead ahead of the packet, in seconds of its current speed, capped in metres. */
const PACKET_LEAD_S = 0.45;
const PACKET_LEAD_MAX_M = 1.6;
const _pkt = { x: 0, y: 0, z: 0 };

export interface PacketWas { key: string; x: number; z: number }

const _lean: Pose = { position: [0, 0, 0], target: [0, 0, 0] };

/** Writes the leaning aim into `out`; false when there is nothing to lean towards. `was` keeps last frame's packet position. */
export function packetAim(s: AppState, shot: Pose, dt: number, was: { current: PacketWas | null }, out: Pose, lens: Lens = liveLens(s)): boolean {
  const p = travellingPacket(s);
  if (!p || s.reducedMotion || !packetWorld(s, p, _pkt)) return false;
  const prev = was.current;
  let lx = 0;
  let lz = 0;
  if (prev && prev.key === p.key && dt > 0) {
    lx = ((_pkt.x - prev.x) / dt) * PACKET_LEAD_S;
    lz = ((_pkt.z - prev.z) / dt) * PACKET_LEAD_S;
    const l = Math.hypot(lx, lz);
    if (l > PACKET_LEAD_MAX_M) { lx *= PACKET_LEAD_MAX_M / l; lz *= PACKET_LEAD_MAX_M / l; }
  }
  if (prev) { prev.key = p.key; prev.x = _pkt.x; prev.z = _pkt.z; } else was.current = { key: p.key, x: _pkt.x, z: _pkt.z };
  const a = findPerson(s, p.link.from);
  const b = findPerson(s, p.link.to);
  if (!a || !b) return false;
  // Where the two are right now: the sender may be up from the desk, walking over to hand the work in person.
  const ha = liveAnchor(s, a).head;
  const hb = liveAnchor(s, b).head;
  if (floorOf(ha[1]) !== floorOf(hb[1])) return false;
  // The furthest lean towards the packet that still keeps both heads readable; none at all if none does.
  let pull = 0;
  _lean.position = shot.position;
  for (const k of PACKET_PULLS) {
    _lean.target[0] = shot.target[0] + (_pkt.x + lx - shot.target[0]) * k;
    _lean.target[1] = shot.target[1] + (_pkt.y - shot.target[1]) * k * 0.5;
    _lean.target[2] = shot.target[2] + (_pkt.z + lz - shot.target[2]) * k;
    if (framesHead(lens, _lean, ha) && framesHead(lens, _lean, hb)) { pull = k; break; }
  }
  out.position = shot.position;
  out.target[0] = shot.target[0] + (_pkt.x + lx - shot.target[0]) * pull;
  out.target[1] = shot.target[1] + (_pkt.y - shot.target[1]) * pull * 0.5;
  out.target[2] = shot.target[2] + (_pkt.z + lz - shot.target[2]) * pull;
  return true;
}
