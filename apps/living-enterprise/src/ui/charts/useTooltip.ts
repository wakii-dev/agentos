/**
 * Chart interaction hooks (interaction.md): one tooltip state per chart, positioned from the
 * pointer in viewport coordinates (the frame renders it in a portal so the right column's
 * overflow never clips it), plus a ResizeObserver width hook for `viewBox` responsiveness.
 */
import { useCallback, useEffect, useRef, useState, type RefObject } from "react";

export interface TooltipRow {
  key: string;
  label: string;
  value: string;
  /** Series colour (CSS value) — rendered as a short line key, never as text colour. */
  color?: string;
  shape?: "line" | "rect";
}

export interface TooltipState {
  x: number;
  y: number;
  title?: string;
  rows: TooltipRow[];
}

export interface PointerLike { clientX: number; clientY: number }

export interface TooltipApi {
  tip: TooltipState | null;
  show(at: PointerLike, content: { title?: string; rows: TooltipRow[] }): void;
  /** Same readout on keyboard focus: anchor at the focused element's box. */
  showAt(el: Element | null, content: { title?: string; rows: TooltipRow[] }): void;
  hide(): void;
}

export function useTooltip(): TooltipApi {
  const [tip, setTip] = useState<TooltipState | null>(null);
  const show = useCallback((at: PointerLike, content: { title?: string; rows: TooltipRow[] }) => {
    setTip({ x: at.clientX, y: at.clientY, title: content.title, rows: content.rows });
  }, []);
  const showAt = useCallback((el: Element | null, content: { title?: string; rows: TooltipRow[] }) => {
    if (!el) return;
    const r = el.getBoundingClientRect();
    setTip({ x: r.left + r.width / 2, y: r.top, title: content.title, rows: content.rows });
  }, []);
  const hide = useCallback(() => setTip(null), []);
  return { tip, show, showAt, hide };
}

export const DEFAULT_CHART_WIDTH = 352;

/** Measured content width of a container (falls back to a sane default where ResizeObserver is absent, e.g. jsdom). */
export function useMeasuredWidth<T extends HTMLElement>(fallback = DEFAULT_CHART_WIDTH): [RefObject<T | null>, number] {
  const ref = useRef<T | null>(null);
  const [width, setWidth] = useState(fallback);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const apply = () => {
      const w = Math.round(el.getBoundingClientRect().width);
      if (w > 0) setWidth(w);
    };
    apply();
    const ro = new ResizeObserver(apply);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, width];
}

/** Stable per-chart id prefix for <defs> (patterns, clip paths) — avoids collisions across instances. */
let seq = 0;
export function useChartId(): string {
  const ref = useRef<string | null>(null);
  if (ref.current === null) ref.current = `ch${++seq}`;
  return ref.current;
}
