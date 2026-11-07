/**
 * Small store selectors for the scene. Discrete slices only (state, selection, partner) — the
 * continuous values (link progress, tMs) are read with `useStore.getState()` inside useFrame.
 */
import type { ActiveLink, WorkerState } from "@/domain/types";
import { selectWorkerState, useStore } from "@/engine/store";

export function useWorkerState(workerId: string): WorkerState {
  return useStore((s) => selectWorkerState(s, workerId));
}

export function useIsSelected(workerId: string): boolean {
  return useStore((s) => s.selectedWorkerId === workerId);
}

export function useIsHovered(workerId: string): boolean {
  return useStore((s) => s.hoveredWorkerId === workerId);
}

export function useReducedMotion(): boolean {
  return useStore((s) => s.reducedMotion);
}

/** Worker at the other end of the most recent active link touching `workerId`, or null. */
export function partnerOf(links: readonly ActiveLink[], workerId: string): string | null {
  for (let i = links.length - 1; i >= 0; i--) {
    const l = links[i];
    if (l.from === workerId) return l.to;
    if (l.to === workerId) return l.from;
  }
  return null;
}

/** Subscribes to a derived primitive (partner id), so re-renders happen only when it changes. */
export function usePartnerOf(workerId: string): string | null {
  return useStore((s) => partnerOf(s.snapshot.links, workerId));
}
