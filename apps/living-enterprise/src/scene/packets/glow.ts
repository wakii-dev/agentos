/**
 * A work packet drawn as light (Stage 6B round 2): a small hot point in the sender's colour, a short
 * fading trail behind it along its route, and a soft flash in the receiver's monitor when it docks.
 * No card, no badge: what is handed over is said by the sender's bubble (speech.ts). Pure: this module
 * only says where each dot of light is, how big and how bright; the packet layer draws every dot of a
 * floor with one instanced mesh. Brightness is a multiplier of the colour in linear HDR: above the
 * bloom threshold (Effects.tsx, 1.2) the head of a mission packet glows; the trail and ambient
 * traffic stay under it, so the light never smears into beams.
 *
 * A mission packet also carries a page (review, intro 04: "a pale blurry ball, it could be taken for a lens flare"): a dot of
 * kind "page" at the head, the document the work is, drawn over the head's glow (packetSlots.ts), under the bloom threshold, so
 * the moving work reads as a sheet of paper with a soft halo and a trail in the status colour, and nothing flashes.
 */
import { packetPoint, type PacketRoute } from "./route";
import type { PacketPhase } from "./timeline";

/** Dots in the trail behind the head (mission), fewer on the lite tier and for ambient traffic. */
export const TAIL_DOTS = 9;
export const TAIL_DOTS_SHORT = 4;
/** Distance between trail dots along the route (m). */
export const TAIL_STEP_M = 0.17;
/** Size of the head's glow sprite (m) and the trail's first dot relative to it. */
export const HEAD_M = 0.34;
const TAIL_START = 0.7;
/** Brightness of a mission head (×colour, linear): over the bloom threshold. */
export const HEAD_GAIN = 3.2;
/** Ambient traffic: smaller and under the bloom threshold. */
export const AMBIENT_SIZE = 0.6;
export const AMBIENT_GAIN = 0.9;
/** The trail's first dot, mission and ambient: under the bloom threshold, so the trail never smears. */
export const TAIL_GAIN = 1.05;
/** The page's sprite (m), the page itself about 4/5 of it (packetSlots.ts PAGE_CELL), and how bright it is at full opacity: paper, under the bloom threshold. */
export const PAGE_M = 0.42;
export const PAGE_GAIN = 1;
const AMBIENT_TAIL_GAIN = 0.3;
/** The receiver's monitor on docking: under the bloom threshold, a soft light and not a flare (it lit a column of air behind the monitor at 2.4). */
const FLASH_M = 0.55;
export const FLASH_GAIN = 1;
/** The flash sits this far over the monitor's centre. */
export const FLASH_LIFT = 0.12;

export type DotKind = "head" | "tail" | "flash" | "page";

/** Receives each dot: world position, sprite size (m), brightness (×colour). */
export type DotSink = (x: number, y: number, z: number, size: number, gain: number, kind: DotKind) => void;

export interface GlowOptions {
  ambient: boolean;
  /** Lite tier (low quality / degraded): a shorter trail. */
  lite: boolean;
  reducedMotion: boolean;
  /** The trail's spacing is multiplied by this (a packet drawn larger than life keeps its trail in proportion). */
  stretch?: number;
}

const _p = { x: 0, y: 0, z: 0 };

/** Every dot of one packet this frame, in the order head, trail (nearest first), page, flash. */
export function packetDots(route: PacketRoute, phase: PacketPhase, o: GlowOptions, emit: DotSink): number {
  let n = 0;
  const size = o.ambient ? AMBIENT_SIZE : 1;
  const gain = (o.ambient ? AMBIENT_GAIN : HEAD_GAIN) * phase.opacity;
  if (phase.shown && gain > 0.002) {
    packetPoint(route, phase.u, phase.lift, phase.dock, _p);
    const shrink = 1 - phase.dock * 0.75;
    emit(_p.x, _p.y, _p.z, HEAD_M * size * shrink, gain, "head");
    n++;
    // The trail: only while it travels (not under reduced motion, not while docking), along the route behind it.
    if (phase.travelling && !o.reducedMotion && route.length > 0) {
      const dots = o.ambient || o.lite ? TAIL_DOTS_SHORT : TAIL_DOTS;
      for (let k = 1; k <= dots; k++) {
        const u = phase.u - (k * TAIL_STEP_M * (o.stretch ?? 1)) / route.length;
        if (u <= 0) break;
        const fade = 1 - k / (dots + 1);
        packetPoint(route, u, phase.lift, 0, _p);
        emit(_p.x, _p.y, _p.z, HEAD_M * size * TAIL_START * (0.45 + 0.55 * fade), (o.ambient ? AMBIENT_TAIL_GAIN * fade : TAIL_GAIN) * phase.opacity * fade, "tail");
        n++;
      }
    }
    if (!o.ambient) {
      packetPoint(route, phase.u, phase.lift, phase.dock, _p);
      emit(_p.x, _p.y, _p.z, PAGE_M * shrink, PAGE_GAIN * phase.opacity, "page");
      n++;
    }
  }
  // Docking: the receiver's monitor takes the light. Mission only.
  if (!o.ambient && phase.flash > 0) {
    const f = o.reducedMotion ? 0.6 : phase.flash;
    emit(route.to[0], route.to[1] + FLASH_LIFT, route.to[2], FLASH_M * (o.reducedMotion ? 1.2 : 1 + 0.8 * (1 - f)), FLASH_GAIN * f, "flash");
    n++;
  }
  return n;
}
