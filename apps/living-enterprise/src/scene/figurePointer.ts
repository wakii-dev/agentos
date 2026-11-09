/**
 * One set of pointer handlers for every figure (the rigged one and the procedural fallback), so they
 * cannot behave differently: hover shows the LED info card (with the grace of NameplateHover.ts, so
 * the pointer can travel from the figure to its card), a click goes to the person and opens their
 * profile, and a right-click or a long press (touch) opens the figure menu (ui/shell/FigureMenu).
 * A figure that unmounts under the pointer (its floor leaves the view, the walk starts) lets go of what it held: its
 * hover, the pointer cursor and a long press still timing (`useFigureHandlers`), so no card, cursor or menu outlives it.
 */
import { useEffect, useMemo } from "react";
import type { ThreeEvent } from "@react-three/fiber";
import { useStore } from "@/engine/store";
import { useFigureMenu } from "@/ui/shell/figureMenuStore";
import { hoverEnter, hoverLeave } from "./NameplateHover";

/** A press held this long without moving opens the menu (touch has no right button). */
export const LONG_PRESS_MS = 520;
const MOVE_TOLERANCE_PX = 8;

let press: { id: string; x: number; y: number; timer: ReturnType<typeof setTimeout> } | null = null;
/** The click that ends a long press must not also open the profile. */
let swallowClick = false;
/** The figure under the pointer, if any. */
let over: string | null = null;

function cancelPress(): void {
  if (press) clearTimeout(press.timer);
  press = null;
}

export interface FigureHandlers {
  onClick(e: ThreeEvent<MouseEvent>): void;
  onPointerOver(e: ThreeEvent<PointerEvent>): void;
  onPointerOut(): void;
  onContextMenu(e: ThreeEvent<MouseEvent>): void;
  onPointerDown(e: ThreeEvent<PointerEvent>): void;
  onPointerUp(): void;
  onPointerMove(e: ThreeEvent<PointerEvent>): void;
}

export function figureHandlers(id: string): FigureHandlers {
  return {
    onClick: (e) => {
      e.stopPropagation();
      if (swallowClick) { swallowClick = false; return; }
      useStore.getState().focusWorker(id);
    },
    onPointerOver: (e) => { e.stopPropagation(); over = id; hoverEnter(id); document.body.style.cursor = "pointer"; },
    onPointerOut: () => { if (over === id) over = null; hoverLeave(id); document.body.style.cursor = ""; cancelPress(); },
    onContextMenu: (e) => {
      e.stopPropagation();
      e.nativeEvent.preventDefault();
      cancelPress();
      useFigureMenu.getState().open(id, e.nativeEvent.clientX, e.nativeEvent.clientY);
    },
    onPointerDown: (e) => {
      if (e.nativeEvent.pointerType !== "touch") return;
      cancelPress();
      const x = e.nativeEvent.clientX;
      const y = e.nativeEvent.clientY;
      press = {
        id, x, y,
        timer: setTimeout(() => {
          press = null;
          swallowClick = true;
          useFigureMenu.getState().open(id, x, y);
        }, LONG_PRESS_MS),
      };
    },
    onPointerUp: () => cancelPress(),
    onPointerMove: (e) => {
      if (press && Math.hypot(e.nativeEvent.clientX - press.x, e.nativeEvent.clientY - press.y) > MOVE_TOLERANCE_PX) cancelPress();
    },
  };
}

/** What a figure leaves behind when it unmounts: its hover and cursor if it was under the pointer, its long press. */
export function releaseFigure(id: string): void {
  if (press?.id === id) cancelPress();
  if (over !== id) return;
  over = null;
  hoverLeave(id);
  document.body.style.cursor = "";
}

/** The handlers for one figure, released on unmount (every figure mounts through this). */
export function useFigureHandlers(id: string): FigureHandlers {
  const handlers = useMemo(() => figureHandlers(id), [id]);
  useEffect(() => () => releaseFigure(id), [id]);
  return handlers;
}
