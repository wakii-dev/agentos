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
