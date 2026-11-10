/**
 * Whether one of the shell's optional layers is on screen right now (engine/display.ts): the
 * visitor's display choice, lifted for a mission the executive gave from the command bar (timeline +
 * mission card until its Value Reveal is dismissed) and for Presentation Mode. One hook for every
 * layer, so the KPI strip, the team strip, the timeline and the mission card cannot disagree.
 */
import type { ReactNode } from "react";
import { commissionLifts, layerVisible, type ShellLayer } from "@/engine/display";
import { useStore } from "@/engine/store";
import { selectRevealOpen, useReveal } from "./reveal/revealStore";

export function useLayer(layer: ShellLayer): boolean {
  const display = useStore((s) => s.display);
  const phase = useStore((s) => s.commission.phase);
  const presenting = useStore((s) => s.presentation.active);
  const revealOpen = useReveal(selectRevealOpen);
  return layerVisible(display, layer, { commissionActive: commissionLifts(phase, revealOpen), presenting });
}

/** Wraps a layer: renders it only while `useLayer` says so. */
export function ShellLayerGate({ layer, children }: { layer: ShellLayer; children: ReactNode }) {
  return useLayer(layer) ? <>{children}</> : null;
}
