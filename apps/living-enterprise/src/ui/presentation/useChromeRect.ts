/**
 * Where the presentation chrome may sit: the 3D stage minus every piece of shell over it, so the KPI
 * strip, timeline, nav, panel and profile drawer stay readable in any layout. Polled, because the
 * panel and the drawer open and close while a scene plays. Null without a stage (tests): the overlay
 * then fills the viewport.
 */
import { useEffect, useState } from "react";
import { freeRect, type Box } from "./chromeRect";

export interface ChromeRect { left: number; top: number; width: number; height: number }

/** Shell pieces plus the command slice's stage overlays (the composer / mobilisation and the running strip). */
const OBSTACLES = ["nav-rail", "header", "kpi-bar", "timeline-bar", "right-panel", "worker-profile", "command-stage", "command-bar"];
const POLL_MS = 400;

function measure(): ChromeRect | null {
  const stage = document.querySelector('[data-testid="stage"]')?.getBoundingClientRect();
  if (!stage) return null;
  const obstacles: Box[] = [];
  for (const id of OBSTACLES) {
    const el = document.querySelector(`[data-testid="${id}"]`);
    // The chrome is hidden during the intro: it still has a box, but nothing to avoid. `visibility`
    // inherits, so a command overlay inside its hidden stage area reads hidden here too.
    if (el && getComputedStyle(el).visibility !== "hidden") obstacles.push(el.getBoundingClientRect());
  }
  const f = freeRect({ left: stage.left, top: stage.top, right: stage.right, bottom: stage.bottom }, obstacles);
  return { left: f.left, top: f.top, width: f.right - f.left, height: f.bottom - f.top };
}

const same = (a: ChromeRect | null, b: ChromeRect | null) =>
  a === b || (!!a && !!b && Math.abs(a.left - b.left) < 1 && Math.abs(a.top - b.top) < 1 && Math.abs(a.width - b.width) < 1 && Math.abs(a.height - b.height) < 1);

export function useChromeRect(scene: number): ChromeRect | null {
  const [rect, setRect] = useState<ChromeRect | null>(null);
  useEffect(() => {
    const apply = () => setRect((prev) => { const next = measure(); return same(prev, next) ? prev : next; });
    apply();
    const id = window.setInterval(apply, POLL_MS);
    window.addEventListener("resize", apply);
    return () => { window.clearInterval(id); window.removeEventListener("resize", apply); };
  }, []);
  // A scene can open the panel or the drawer: measure right after it paints, then keep polling.
  useEffect(() => {
    const id = requestAnimationFrame(() => setRect((prev) => { const next = measure(); return same(prev, next) ? prev : next; }));
    return () => cancelAnimationFrame(id);
  }, [scene]);
  return rect;
}
