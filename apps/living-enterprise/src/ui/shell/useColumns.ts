/**
 * How many equal columns of at least `minWidth` fit a measured element, and how wide each is, so a
 * row of cards shows whole cards: the last visible one is never cut by the edge. Pure arithmetic in
 * `columnsFor` / `widthFor`; the hook measures with a ResizeObserver and also reports the measured
 * width, for layouts that choose their own column count. Before the first measurement (and in jsdom,
 * where boxes have no size) the cards keep `minWidth`.
 */
import { useEffect, useRef, useState, type RefObject } from "react";

export interface Columns { count: number; width: number }
export interface Measured extends Columns { available: number }

/** Width of each of `count` equal columns in `available`, gaps between them. */
export function widthFor(available: number, count: number, gap: number): number {
  return Math.floor((available - (count - 1) * gap) / count);
}

export function columnsFor(available: number, minWidth: number, gap: number): Columns {
  if (available <= 0) return { count: 1, width: minWidth };
  const count = Math.max(1, Math.floor((available + gap) / (minWidth + gap)));
  return { count, width: widthFor(available, count, gap) };
}

export function useColumns<T extends HTMLElement>(minWidth: number, gap: number): { ref: RefObject<T | null>; columns: Measured } {
  const ref = useRef<T>(null);
  const [columns, setColumns] = useState<Measured>({ count: 1, width: minWidth, available: 0 });
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const measure = () => {
      const available = el.clientWidth;
      const next = { ...columnsFor(available, minWidth, gap), available };
      setColumns((prev) => (prev.count === next.count && prev.width === next.width && prev.available === next.available ? prev : next));
    };
    measure();
    window.addEventListener("resize", measure);
    let observer: ResizeObserver | null = null;
    if (typeof ResizeObserver !== "undefined") {
      observer = new ResizeObserver(measure);
      observer.observe(el);
    }
    return () => { window.removeEventListener("resize", measure); observer?.disconnect(); };
  }, [minWidth, gap]);
  return { ref, columns };
}
