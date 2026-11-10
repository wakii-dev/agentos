/**
 * Places the Mission HUD: reads where the active workers' nameplates are right now and picks a slot
 * that does not cover them (see hudSlots.ts). Polled, not per frame — plates move with the camera,
 * and a HUD that reacts within 200 ms is indistinguishable while costing a handful of rect reads.
 */
import { useLayoutEffect, useState, type RefObject } from "react";
import { selectHuman, selectMission, selectWorker, useStore, type AppState } from "@/engine/store";
import { BOTTOM_INSET, DRAWER_W, MARGIN, PANEL_W } from "./layout";
import { pickHudSlot, slotRects, SLOT_ORDER, workerObstacle, type HudSlot, type Rect } from "./hudSlots";

const POLL_MS = 200;
/** Other floating pieces that share the stage with the HUD and would end up under or over it. */
const FLOATING = ['[data-testid="presentation-chrome"]', '[data-testid="mission-beat"]', '[data-testid="command-bar"]', '[data-testid="command-stage"]', '[data-testid="mobilisation"]'];

export interface HudPlacement { slot: HudSlot; x: number; y: number }

function visibleRect(el: Element | null): Rect | null {
  const r = el?.getBoundingClientRect();
  return r && r.width > 0 && r.height > 0 ? { left: r.left, top: r.top, right: r.right, bottom: r.bottom } : null;
}

function activeWorkerIds(s: AppState): Set<string> {
  const ids = new Set<string>();
  for (const step of selectMission(s).steps) {
    const status = s.snapshot.steps[step.id]?.status;
    if (status === "running" || status === "awaiting_approval") ids.add(step.workerId);
  }
  if (s.selectedWorkerId) ids.add(s.selectedWorkerId);
  return ids;
}

function allPeople(): Rect[] {
  const out: Rect[] = [];
  document.querySelectorAll('[data-testid^="nameplate-"]').forEach((el) => {
    const plate = visibleRect(el);
    if (plate) out.push(workerObstacle(plate));
  });
  return out;
}

function obstaclesOf(s: AppState): Rect[] {
  const ids = activeWorkerIds(s);
  // Nobody is working (the mission is over): then keep off everyone, heads and speech bubbles included.
  const out: Rect[] = ids.size === 0 ? allPeople() : [];
  for (const id of ids) {
    const plate = visibleRect(document.querySelector(`[data-testid="nameplate-${id}"]`));
    if (plate) out.push(workerObstacle(plate));
  }
  for (const selector of FLOATING) {
    const piece = visibleRect(document.querySelector(selector));
    if (piece) out.push(piece);
  }
  return out;
}

/** A profile is on screen: the selected id still resolves to someone (it may not after leaving Demo Mode). */
export function selectDrawerOpen(s: AppState): boolean {
  return !!selectWorker(s, s.selectedWorkerId) || !!selectHuman(s, s.selectedWorkerId);
}

/** Distance from the viewport's right edge to the free stage, past the drawer or the open panel. */
export function rightInset(s: AppState): number {
  if (selectDrawerOpen(s)) return MARGIN + DRAWER_W + MARGIN;
  return s.panelOpen ? MARGIN + PANEL_W + MARGIN : MARGIN;
}

export function useHudSlot(ref: RefObject<HTMLElement | null>, obstacles: (s: AppState) => Rect[] = obstaclesOf, maxPlacements = Infinity): HudPlacement {
  const [placement, setPlacement] = useState<HudPlacement>({ slot: SLOT_ORDER[0], x: 0, y: 0 });

  // Layout effect: the first placement lands before paint, so the HUD never flies in from (0, 0).
  useLayoutEffect(() => {
    let current: HudSlot = SLOT_ORDER[0];
    let placed = 0;
    const place = () => {
      if (placed >= maxPlacements) return;
      placed += 1;
      const el = ref.current;
      if (!el) return;
      const s = useStore.getState();
      const slots = slotRects(
        { width: window.innerWidth, height: window.innerHeight },
        { width: el.offsetWidth, height: el.offsetHeight },
        { right: rightInset(s), bottom: BOTTOM_INSET },
      );
      current = pickHudSlot(current, slots, obstacles(s));
      const { left: x, top: y } = slots[current];
      setPlacement((prev) => (prev.slot === current && prev.x === x && prev.y === y ? prev : { slot: current, x, y }));
    };
    place();
    const id = window.setInterval(place, POLL_MS);
    return () => window.clearInterval(id);
  }, [ref, obstacles, maxPlacements]);

  return placement;
}
