/**
 * The X-Ray value labels (spec R-24): DOM cards, one per department, drawn by ui/xray/XrayLabels.tsx and
 * placed every frame over the middle of their zone by the scene (scene/xray/index.tsx), with the name tags'
 * own layout solver (nameplateLayout.layoutPlates): never on one another, never on the floating UI, the pod
 * banners or the name tags; a card that would have to move far from its zone is hidden instead. DOM, so no
 * draw call.
 */
import type { DepartmentId } from "@/domain/types";
import type { Rect } from "../nameplateLayout";

export const xrayLabels = new Map<DepartmentId, HTMLElement>();

export function registerXrayLabel(id: DepartmentId, el: HTMLElement | null): void {
  if (el) xrayLabels.set(id, el);
  else xrayLabels.delete(id);
}

/**
 * What the cards keep off, measured in the page (viewport px): the floating UI by test id, and every pod
 * banner and name tag on screen. The X-Ray cards themselves are not in it (the solver places them).
 */
export const LABEL_OBSTACLES = [
  '[data-testid="top-band"]', '[data-testid="header"]', '[data-testid="kpi-bar"]', '[data-testid="pod-strip"]', '[data-testid="pod-legend"]',
  '[data-testid="nav-rail"]', '[data-testid="right-panel"]', '[data-testid="worker-profile"]', '[data-testid="timeline-bar"]',
  '[data-testid="mission-hud"]', '[data-testid="watch-card"]', '[data-testid="watch-quiet"]', '[data-testid="xray-panel"]', '[data-testid="xray-dock"]',
  '[data-testid="command-pill-wrap"]', '[data-testid="ask-answer"]', '[data-testid="walk-dock"] > *', '[data-testid^="pulse"]',
  '[data-testid^="pod-banner-"]', '[data-testid^="nameplate-"]:not([data-testid="nameplate-layer"])', '[data-testid^="speech-"]',
].join(",");

/** Rects of every visible obstacle (viewport px). */
export function obstacleRects(doc: Document): Rect[] {
  const out: Rect[] = [];
  doc.querySelectorAll(LABEL_OBSTACLES).forEach((el) => {
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) return;
    if ((el as HTMLElement).style?.visibility === "hidden" || getComputedStyle(el).visibility === "hidden") return;
    out.push({ l: r.left, t: r.top, r: r.right, b: r.bottom });
  });
  return out;
}
