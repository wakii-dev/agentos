/**
 * The follow camera's lean towards a travelling packet (split out of CameraRig.tsx, size budget): the
 * two-shot of a handoff stays, its aim leans towards the packet a little ahead of it, as far as still
 * holds both ends in the lens. Between floors there is no two-shot (followCamera frames the receiver),
 * so nothing leans.
 */
import type { AppState } from "@/engine/store";
import { floorOf } from "@/engine/levels";
import { workerAnchor, type Pose } from "./anchors";
import { travellingPacket } from "./packets/timeline";
import { packetWorld } from "./packets/where";
import { findPerson } from "./people";

/** While a packet travels the aim leans up to this far (0..1) from the two-shot's centre towards the packet, less when that would lose an end. */
const PACKET_PULLS = [0.45, 0.3, 0.15];
/** Both ends must stay this far inside the lens's half-width (48° at 16:10 is ±36°) while the aim leans. */
const ENDS_IN_RAD = (30 * Math.PI) / 180;
/** Lead ahead of the packet, in seconds of its current speed, capped in metres. */
const PACKET_LEAD_S = 0.45;
const PACKET_LEAD_MAX_M = 1.6;
const _pkt = { x: 0, y: 0, z: 0 };

export interface PacketWas { key: string; x: number; z: number }

/** Is `p` within ENDS_IN_RAD of the aim from `cam` to (tx, tz), in plan view? */
function inLens(cam: readonly number[], tx: number, tz: number, p: readonly number[]): boolean {
  const d = Math.atan2(p[0] - cam[0], p[2] - cam[2]) - Math.atan2(tx - cam[0], tz - cam[2]);
  return Math.abs(Math.atan2(Math.sin(d), Math.cos(d))) < ENDS_IN_RAD;
}

/** Writes the leaning aim into `out`; false when there is nothing to lean towards. `was` keeps last frame's packet position. */
export function packetAim(s: AppState, shot: Pose, dt: number, was: { current: PacketWas | null }, out: Pose): boolean {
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
  const ha = workerAnchor(a).head;
  const hb = workerAnchor(b).head;
  if (floorOf(ha[1]) !== floorOf(hb[1])) return false;
  // The furthest lean towards the packet that still holds both ends; none at all if none does.
  let pull = 0;
  for (const k of PACKET_PULLS) {
    const tx = shot.target[0] + (_pkt.x + lx - shot.target[0]) * k;
    const tz = shot.target[2] + (_pkt.z + lz - shot.target[2]) * k;
    if (inLens(shot.position, tx, tz, ha) && inLens(shot.position, tx, tz, hb)) { pull = k; break; }
  }
  out.position = shot.position;
  out.target[0] = shot.target[0] + (_pkt.x + lx - shot.target[0]) * pull;
  out.target[1] = shot.target[1] + (_pkt.y - shot.target[1]) * pull * 0.5;
  out.target[2] = shot.target[2] + (_pkt.z + lz - shot.target[2]) * pull;
  return true;
}
