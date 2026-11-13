/**
 * The figure menu's one piece of state: whose menu is open and where (viewport px). The scene opens it
 * (right-click or long-press on a figure: scene/figurePointer.ts); the shell draws it (FigureMenu.tsx).
 */
import { create } from "zustand";

export interface FigureMenuAt { id: string; x: number; y: number }

interface FigureMenuState {
  at: FigureMenuAt | null;
  open(id: string, x: number, y: number): void;
  close(): void;
}

export const useFigureMenu = create<FigureMenuState>()((set) => ({
  at: null,
  open: (id, x, y) => set({ at: { id, x, y } }),
  close: () => set({ at: null }),
}));

/** Radius of the ring of actions around the pointer, px. */
export const MENU_RADIUS = 66;
/** Half the size of one action button, px. */
const BUTTON_HALF = 22;

/**
 * The menu's centre: where it was asked for, moved inside the viewport so every action is on screen.
 * Pure, so the "never off-screen" promise is tested.
 */
export function menuCentre(x: number, y: number, width: number, height: number): { x: number; y: number } {
  const pad = MENU_RADIUS + BUTTON_HALF + 8;
  const clamp = (v: number, lo: number, hi: number) => (hi < lo ? (lo + hi) / 2 : Math.min(hi, Math.max(lo, v)));
  return { x: clamp(x, pad, width - pad), y: clamp(y, pad, height - pad) };
}

/** Where action `i` of `n` sits around the centre: the first at the top, then clockwise. */
export function actionOffset(i: number, n: number): { dx: number; dy: number } {
  const a = -Math.PI / 2 + (i / n) * Math.PI * 2;
  return { dx: Math.cos(a) * MENU_RADIUS, dy: Math.sin(a) * MENU_RADIUS };
}
