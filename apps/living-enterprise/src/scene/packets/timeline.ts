/**
 * Work packets: when one digital colleague hands work to another, a small point of light (glow.ts)
 * rises from the sender's monitor, travels the aisles and docks into the receiver's monitor, while
 * the sender's bubble says what is handed over (owner, 2026-11-07: "thông minh hơn là việc bắn các
 * tia sáng"). This module is the timing: which
 * live links are drawn as packets right now, and where each one is in its short life. Pure over the
 * store state, one answer for the packet layer, the camera, the bubbles and the name tags.
 *
 * A link's `progress` runs 0..1 over LINK_DURATION_MS of mission time. Several links leaving one
 * sender at the same moment (the coordinator dispatching to a team) leave ~150 ms apart: each gets a
 * small `delay` and its own `local` progress. A person never sends a packet: people hand work over in
 * person (encounters.ts).
 */
import type { ActiveLink } from "@/domain/types";
import { LINK_DURATION_MS } from "@/engine/projection";
import { DEFAULT_SPEED, type AppState } from "@/engine/store";

/** Packets drawn at once, whatever the traffic; mission handoffs always come first. */
export const MAX_PACKETS = 12;
/** Background (ambient) packets at most, so the mission is never drowned out; fewer on the lite tier. */
export const MAX_AMBIENT = 8;
export const MAX_AMBIENT_LITE = 4;
/** End of the rise out of the sender's monitor, in local progress. */
export const RISE_END = 0.05;
/** The packet reaches the receiver's monitor. */
export const DOCK_AT = 0.4;
/** The packet has sunk into the receiver's monitor. */
export const DOCK_END = 0.46;
/** How long the monitor glows after docking, in local progress. */
export const FLASH_LEN = 0.14;
/** The "+1" in the receiver's inbox stays this long (≈ 2.5 s at the default speed). */
export const BADGE_END = 0.9;
/** The landing pulse on the receiver's name tag, in local progress after docking. */
export const LAND_PULSE = 0.16;
/** 150 ms of real time between packets fanned out by one sender, in progress units at the default speed. */
export const STAGGER_STEP = (150 * DEFAULT_SPEED) / LINK_DURATION_MS;

/** A handoff over a line longer than this (m) is filmed from its receiver (followLong.ts): the far end is not who the frame is about. */
export const LONG_LINE_M = 9;

export interface Packet {
  link: ActiveLink;
  /** `from>to#stepId`: stable while the link lives. */
  key: string;
  ambient: boolean;
  /** Fan-out delay in progress units; the packet is not shown before it. */
  delay: number;
  /** The link's progress with the delay taken out, 0..1. */
  local: number;
}

type Src = Pick<AppState, "display" | "snapshot" | "humans" | "mode" | "playback">;
type Flow = Pick<AppState, "snapshot" | "humans" | "mode">;

export const packetKey = (l: Pick<ActiveLink, "from" | "to" | "stepId">) => `${l.from}>${l.to}#${l.stepId}`;

/** Simultaneous links from one sender (same progress, ±1 ms of mission time) leave one after another. */
const SAME_MOMENT = 1 / LINK_DURATION_MS;

/** Every link a digital worker sends, with its fan-out delay: mission first, ambient after, capped. */
export function packetsFrom(links: readonly ActiveLink[], humans: ReadonlySet<string>, maxAmbient = MAX_AMBIENT): Packet[] {
  const mission: Packet[] = [];
  const ambient: Packet[] = [];
  const bySender = new Map<string, { p: number; rank: number }>();
  // Oldest first, so the first packet of a burst leaves first; ties keep the script's order.
  const order = links.map((l, i) => ({ l, i })).sort((a, b) => b.l.progress - a.l.progress || a.i - b.i);
  for (const { l } of order) {
    if (humans.has(l.from)) continue;
    const prev = bySender.get(l.from);
    const rank = prev && Math.abs(prev.p - l.progress) <= SAME_MOMENT ? prev.rank + 1 : 0;
    bySender.set(l.from, { p: prev && rank > 0 ? prev.p : l.progress, rank });
    const delay = rank * STAGGER_STEP;
    const local = l.progress < delay ? 0 : Math.min(1, (l.progress - delay) / (1 - delay));
    const packet: Packet = { link: l, key: packetKey(l), ambient: !!l.ambient, delay, local };
    (l.ambient ? ambient : mission).push(packet);
  }
  const shown = (p: Packet) => p.link.progress >= p.delay;
  const m = mission.filter(shown).slice(0, MAX_PACKETS);
  const a = ambient.filter(shown).slice(0, Math.max(0, Math.min(maxAmbient, MAX_PACKETS - m.length)));
  return [...m, ...a];
}

/** Per snapshot: every consumer in one frame shares one answer (and one allocation). */
interface Entry { humans: unknown; all: Packet[]; allLite: Packet[]; mission: Packet[] }
const memo = new WeakMap<readonly ActiveLink[], Entry>();
const EMPTY: Entry = { humans: null, all: [], allLite: [], mission: [] };

/** Scripted work (packets, handoff bubbles) is Demo Mode only: Live Mode never shows simulated activity. */
function compute(s: Flow): Entry {
  const links = s.snapshot.links;
  if (s.mode !== "demo" || links.length === 0) return EMPTY;
  const hit = memo.get(links);
  if (hit && hit.humans === s.humans) return hit;
  const all = packetsFrom(links, new Set(s.humans.map((h) => h.id)), MAX_AMBIENT);
  const mission = all.filter((p) => !p.ambient);
  const allLite = [...mission, ...all.filter((p) => p.ambient).slice(0, MAX_AMBIENT_LITE)];
  const entry = { humans: s.humans, all, allLite, mission };
  memo.set(links, entry);
  return entry;
}

/**
 * The packets drawn right now (mission + ambient), or none when the work flow is switched off. Once the
 * mission has finished the clock stops: background packets would hang mid-air under the Value Reveal,
 * so only the mission's own are drawn then.
 */
export function packetsOf(s: Src, lite = false): Packet[] {
  if (!s.display.workFlow) return [];
  const e = compute(s);
  if (s.playback === "finished") return e.mission;
  return lite ? e.allLite : e.all;
}

/** Mission handoffs drawn as packets right now (never ambient traffic). */
export function missionPacketsOf(s: Src): Packet[] {
  return s.display.workFlow ? compute(s).mission : [];
}

/** Mission handoffs whatever the toggle: the bubbles of a mission handoff stay when the packets are off. */
export function missionHandoffsOf(s: Flow): Packet[] {
  return compute(s).mission;
}

export interface PacketPhase {
  /** Visible at all. */
  shown: boolean;
  /** Along the route, 0 at the sender's monitor, 1 at the receiver's. */
  u: number;
  /** 0 at the sender's monitor, 1 at travelling height (the rise). */
  lift: number;
  /** 0..1 sinking into the receiver's monitor. */
  dock: number;
  opacity: number;
  /** Still on its way: the camera tracks it, the floor trace is drawn. */
  travelling: boolean;
  /** Receiver's monitor glow, 0..1. */
  flash: number;
  /** Receiver's "+1" inbox badge, 0..1. */
  badge: number;
}

const clamp01 = (x: number) => Math.min(1, Math.max(0, x));
const smooth = (a: number, b: number, x: number) => { const t = clamp01((x - a) / (b - a)); return t * t * (3 - 2 * t); };
const easeInOut = (t: number) => (t < 0.5 ? 2 * t * t : 1 - 2 * (1 - t) * (1 - t));

/**
 * Where a packet is in its life. Reduced motion: no travel; the packet fades in at the receiver,
 * the badge shows steadily, nothing pulses.
 */
export function packetPhase(local: number, reducedMotion: boolean, out: PacketPhase = blankPhase()): PacketPhase {
  const badgeFade = 1 - smooth(BADGE_END - 0.08, BADGE_END, local);
  out.badge = local >= DOCK_AT && local < BADGE_END ? badgeFade : 0;
  if (reducedMotion) {
    const fade = smooth(0, 0.06, local) * (1 - smooth(DOCK_END - 0.02, DOCK_END + 0.04, local));
    out.shown = fade > 0.001;
    out.u = 1; out.lift = 1; out.dock = 0; out.opacity = fade; out.travelling = false;
    out.flash = out.badge > 0 ? 0.6 : 0;
    return out;
  }
  out.lift = smooth(0, RISE_END, local);
  out.u = local <= RISE_END ? 0 : easeInOut(clamp01((local - RISE_END) / (DOCK_AT - RISE_END)));
  out.dock = smooth(DOCK_AT, DOCK_END, local);
  out.travelling = local < DOCK_AT;
  out.shown = local < DOCK_END;
  out.opacity = smooth(0, 0.02, local) * (1 - out.dock * 0.7);
  out.flash = local >= DOCK_AT ? Math.max(0, 1 - (local - DOCK_AT) / FLASH_LEN) : 0;
  return out;
}

export function blankPhase(): PacketPhase {
  return { shown: false, u: 0, lift: 0, dock: 0, opacity: 0, travelling: false, flash: 0, badge: 0 };
}

/** How strongly the receiver's name tag pulses right now: 0 before docking and after the pulse. */
export function landingPulse(local: number): number {
  if (local < DOCK_AT) return 0;
  const u = (local - DOCK_AT) / LAND_PULSE;
  return u >= 1 ? 0 : 1 - u * u;
}

/**
 * The mission handoff the camera rides with (the two-shot moment), else null: of those still on their
 * way, the one that left first, so a new dispatch never cuts a flight short. Ambient never counts.
 * Independent of the work-flow toggle: a display switch never moves the camera.
 */
export function travellingPacket(s: Flow): Packet | null {
  let best: Packet | null = null;
  for (const p of missionHandoffsOf(s)) if (p.local < DOCK_AT && (!best || p.local > best.local)) best = p;
  return best;
}
