/**
 * Which figure is on the floor, and where its seated head is. The rigged model leans 0.29 m forward
 * of the chair's centre; the procedural fallback (software renderers, model not loaded) sits
 * upright, its head about 0.08 m forward. Every marker that must sit on a head (tag, bubble, progress
 * bar, stream landing) reads the lean from here, so it is on the head of the figure actually
 * drawn — on SwiftShader a 0.29 m lean put every marker a hand's width in front of its owner.
 * Set once by Office3D when it decides which figure to use.
 */
import type { Mission, WorkerState } from "@/domain/types";

export type FigureKind = "rigged" | "simple";

const SEATED_HEAD_Z_BY_FIGURE: Record<FigureKind, number> = { rigged: 0.29, simple: 0.08 };

let current: FigureKind = "rigged";

export function setFigureKind(kind: FigureKind): void {
  current = kind;
}

export function figureKind(): FigureKind {
  return current;
}

/** How far forward of the chair's centre the seated head of the drawn figure is. */
export function seatedHeadZ(): number {
  return SEATED_HEAD_Z_BY_FIGURE[current];
}

/**
 * How each kind works at the desk (KINDS, owner 2026-11-08): a pure function of time, nothing frozen.
 * People are varied: typing, reading, a phone call, a coffee, a moment's fidget. A digital worker (AI or
 * automation) never idles: it types (faster, smaller, steadier than a person) or reads its output, with
 * no phone or coffee. An automation worker does it all from its seat (automation/station.ts).
 */
export type DeskHabit = "typing" | "reading" | "phone" | "coffee" | "still";
export function deskHabit(human: boolean, phase: number, seconds: number): DeskHabit {
  const slot = Math.floor((seconds + phase * 37) / (human ? 9 : 6));
  const roll = Math.abs(Math.sin(slot * 12.9898 + phase * 78.233) * 43758.5453) % 1;
  if (human) return roll < 0.4 ? "typing" : roll < 0.62 ? "reading" : roll < 0.78 ? "phone" : roll < 0.92 ? "coffee" : "still";
  return roll < 0.82 ? "typing" : "reading";
}

/** Typing cadence: key rate (rad/s), hand travel (m) up/down and in/out, head bob while typing (rad). */
export interface TypingCadence { rate: number; lift: number; travel: number; head: number }
export const TYPING: Record<"ai" | "human", TypingCadence> = {
  human: { rate: 9, lift: 0.008, travel: 0.012, head: 0.03 },
  ai: { rate: 17, lift: 0.004, travel: 0.006, head: 0.008 },
};

// ── Character (owner 2026-11-08): a digital worker is friendly and calm, and never says what is not so ──
//
// Everything below is pure. What a worker shows comes from its real state and from its own beats in the
// mission (a step it finished, work it handed over or received, a failure, an approval it asked for), so
// the same (mission, time, state) always gives the same cue. Live Mode has no mission timeline: there the
// cue comes from the state alone (waiting for approval), and nothing that needs a moment is played.

/** One thing that happened to one worker in a mission. */
export type BeatKind = "finish" | "handover" | "arrive" | "fail" | "ask";
export interface Beat {
  /** Mission ms. */
  t: number;
  kind: BeatKind;
  /** handover: who receives it; arrive by handoff: who sent it; ask: who decides (null: nobody named). */
  other: string | null;
}

const beatMemo = new WeakMap<Mission, ReadonlyMap<string, readonly Beat[]>>();

/** Every worker's beats, in time order, from the mission's events. Memoised per mission. */
export function beatsOf(m: Mission): ReadonlyMap<string, readonly Beat[]> {
  const hit = beatMemo.get(m);
  if (hit) return hit;
  const owner = new Map(m.steps.map((s) => [s.id, s.workerId]));
  const out = new Map<string, Beat[]>();
  const add = (id: string | undefined, b: Beat) => {
    if (!id) return;
    const list = out.get(id);
    if (list) list.push(b); else out.set(id, [b]);
  };
  for (const e of m.events) {
    if (e.type === "step.started" || e.type === "step.retried") add(owner.get(e.stepId), { t: e.t, kind: "arrive", other: null });
    else if (e.type === "step.completed") add(owner.get(e.stepId), { t: e.t, kind: "finish", other: null });
    else if (e.type === "step.failed") add(owner.get(e.stepId), { t: e.t, kind: "fail", other: null });
    else if (e.type === "approval.requested") add(owner.get(e.stepId), { t: e.t, kind: "ask", other: e.approverId ?? null });
    else if (e.type === "handoff") {
      add(e.from, { t: e.t, kind: "handover", other: e.to });
      add(e.to, { t: e.t, kind: "arrive", other: e.from });
    }
  }
  for (const list of out.values()) list.sort((a, b) => a.t - b.t);
  beatMemo.set(m, out);
  return out;
}

/**
 * cheer: a small arm raise for a step just finished. wave: a short wave to whoever it just handed work
 * to. await: turned towards the approver, still, for as long as it waits. scratch: a head scratch when
 * a step has just failed. Automation workers do all of it seated.
 */
export type Reaction = "cheer" | "wave" | "await" | "scratch";
/** The face's expression, subtle: a smile for a step just finished, brows lifted for work just arrived. */
export type FaceMood = "neutral" | "smile" | "attentive";
/** The arm gestures, which count against the at-most-3 on screen. Waiting is a turn of the head. */
export const PROMINENT: ReadonlySet<Reaction> = new Set<Reaction>(["cheer", "wave", "scratch"]);

/** Real seconds (at the playback speed) each one lasts: small and about a second, never a loop. */
export const REACT_S = 1.1;
export const SCRATCH_S = 1.4;
export const SMILE_S = 1.8;
export const ATTENTIVE_S = 1.0;

export interface Cue {
  reaction: Reaction | null;
  /** 0..1 through a one-off reaction; 1 for one held by the state (await). */
  u: number;
  /** Seconds into it (the hand's small to-and-fro). */
  s: number;
  /** Who it is aimed at: the receiver of a wave, the approver awaited; null when nobody is named. */
  towards: string | null;
  face: FaceMood;
}
export const NO_CUE: Cue = { reaction: null, u: 0, s: 0, towards: null, face: "neutral" };

/** The latest of `kinds` at or before `tMs`; of two at the same moment, the one listed first in `kinds`. */
function latest(beats: readonly Beat[], kinds: readonly BeatKind[], tMs: number): Beat | null {
  let found: Beat | null = null;
  for (let i = beats.length - 1; i >= 0; i--) {
    const b = beats[i];
    if (b.t > tMs || !kinds.includes(b.kind)) continue;
    if (found && b.t < found.t) break;
    if (!found || kinds.indexOf(b.kind) < kinds.indexOf(found.kind)) found = b;
  }
  return found;
}

const clamp01 = (v: number) => Math.min(1, Math.max(0, v));

/**
 * PURE and total over every state. `msPerS`: mission ms per real second at the current playback.
 * The state comes first, so a cue never contradicts it: failed only ever scratches, waiting only waits,
 * offline shows nothing, and a cheer or a wave plays only while the worker is in a state that is not
 * a problem (idle, working, collaborating, completed).
 */
export function cueAt(beats: readonly Beat[], state: WorkerState, tMs: number, msPerS: number): Cue {
  const since = (b: Beat | null) => (b ? (tMs - b.t) / msPerS : Number.POSITIVE_INFINITY);
  switch (state) {
    case "OFFLINE":
      return NO_CUE;
    case "FAILED": {
      const s = since(latest(beats, ["fail"], tMs));
      return s < SCRATCH_S ? { reaction: "scratch", u: clamp01(s / SCRATCH_S), s, towards: null, face: "neutral" } : NO_CUE;
    }
    case "WAITING_APPROVAL": {
      const ask = latest(beats, ["ask"], tMs);
      return { reaction: "await", u: 1, s: Number.isFinite(since(ask)) ? since(ask) : 0, towards: ask?.other ?? null, face: "neutral" };
    }
    case "IDLE":
    case "WORKING":
    case "COLLABORATING":
    case "COMPLETED": {
      const mood = latest(beats, ["arrive", "finish"], tMs);
      const ms = since(mood);
      const face: FaceMood = mood?.kind === "finish" && ms < SMILE_S ? "smile" : mood?.kind === "arrive" && ms < ATTENTIVE_S ? "attentive" : "neutral";
      const done = latest(beats, ["handover", "finish"], tMs);
      const s = since(done);
      if (!done || s >= REACT_S) return { ...NO_CUE, face };
      return done.kind === "handover"
        ? { reaction: "wave", u: clamp01(s / REACT_S), s, towards: done.other, face }
        : { reaction: "cheer", u: clamp01(s / REACT_S), s, towards: null, face };
    }
    default: {
      const never: never = state;
      throw new Error(`cueAt: unknown state ${String(never)}`);
    }
  }
}

/** A worker's own number, spread evenly (FNV-1a): one blink rhythm per id. */
function seedOf(id: string): number {
  let h = 2166136261;
  for (let i = 0; i < id.length; i++) { h ^= id.charCodeAt(i); h = Math.imul(h, 16777619); }
  return h >>> 0;
}
const unit = (a: number, b: number) => { const x = Math.sin(a * 12.9898 + b * 78.233) * 43758.5453; return x - Math.floor(x); };

/** Blinks fall one to a window of this many seconds, at a different place in each, and some windows have none. */
export const BLINK_WINDOW_S = 4.2;
export const BLINK_S = 0.24;

/**
 * How shut the eyes are, 0 open … 1 shut, at `seconds` on the wall clock: a natural blink at a slow,
 * irregular rate (never closer than 0.4 of a window apart, about 1.7 s), at moments that differ from
 * worker to worker and are always the same for one id.
 */
export function blinkAt(id: string, seconds: number): number {
  const seed = seedOf(id);
  const t = seconds + (seed % 1000) * 0.0137;
  const w = Math.floor(t / BLINK_WINDOW_S);
  if (unit(seed % 7919, w) < 0.2) return 0;
  const at = w * BLINK_WINDOW_S + BLINK_WINDOW_S * (0.2 + 0.6 * unit(w, seed % 104729));
  const d = (t - at) / BLINK_S;
  if (d < 0 || d >= 1) return 0;
  // Shut quickly, open a little slower, as eyelids do.
  return d < 0.35 ? Math.sin((d / 0.35) * (Math.PI / 2)) : Math.cos(((d - 0.35) / 0.65) * (Math.PI / 2));
}

/** At most this many prominent reactions on screen at once (calm limits). */
export const MAX_PROMINENT = 3;
export interface ReactionBid {
  id: string;
  /** In the story: selected, hovered, followed, or in a stream on screen. */
  relevant: boolean;
  /** Metres from the camera. */
  dist: number;
}

/**
 * PURE: who may play a prominent reaction now, of those who have one to play. Mission-relevant first,
 * then whoever is already playing one (a gesture is not cut off by a newcomer), then the nearest; ties by id.
 */
export function pickProminent(bids: readonly ReactionBid[], playing: ReadonlySet<string>, max = MAX_PROMINENT): Set<string> {
  const order = [...bids].sort((a, b) =>
    Number(b.relevant) - Number(a.relevant)
    || Number(playing.has(b.id)) - Number(playing.has(a.id))
    || a.dist - b.dist
    || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  return new Set(order.slice(0, Math.max(0, max)).map((b) => b.id));
}
