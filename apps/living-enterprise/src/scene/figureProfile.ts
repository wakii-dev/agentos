/**
 * Which figure is on the floor, and where its seated head is. The rigged model leans 0.29 m forward
 * of the chair's centre; the procedural fallback (software renderers, model not loaded) sits
 * upright, its head about 0.08 m forward. Every marker that must sit on a head (emblem, stem, tag,
 * bubble, stream landing) reads the lean from here, so it is on the head of the figure actually
 * drawn — on SwiftShader a 0.29 m lean put every emblem a hand's width in front of its owner.
 * Set once by Office3D when it decides which figure to use.
 */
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
 * People are varied: typing, reading, a phone call, a coffee, a moment's fidget. An AI worker never
 * idles: it types (faster, smaller, steadier than a person) or reads its output, with no phone or coffee.
 * (Automation workers are stations, automation/station.ts: no figure, no habits.)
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
