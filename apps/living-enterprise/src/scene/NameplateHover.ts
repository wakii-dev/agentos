/**
 * Hover intent shared by the figures, their name tags and the LED info card: entering any of them
 * hovers the person at once; leaving waits a moment (`HOVER_GRACE_MS`) before letting go, so the
 * pointer can travel from the figure to its card (or back) without the card flickering away.
 */
import { useStore } from "@/engine/store";

export const HOVER_GRACE_MS = 160;

let timer: ReturnType<typeof setTimeout> | null = null;

function cancel(): void {
  if (timer !== null) clearTimeout(timer);
  timer = null;
}

export function hoverEnter(id: string): void {
  cancel();
  const s = useStore.getState();
  if (s.hoveredWorkerId !== id) s.hoverWorker(id);
}

export function hoverLeave(id: string): void {
  cancel();
  timer = setTimeout(() => {
    timer = null;
    const s = useStore.getState();
    if (s.hoveredWorkerId === id) s.hoverWorker(null);
  }, HOVER_GRACE_MS);
}
