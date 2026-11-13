/**
 * Scroll affordance for floating panels: fades only the edges that have more content beyond them,
 * so a section cut by the fold reads as "keep scrolling", never as a clipped layout.
 */
import { useEffect, useRef, useState, type CSSProperties, type RefObject } from "react";

export type ScrollAxis = "x" | "y";
export interface ScrollEdges { start: boolean; end: boolean }

/** Sub-pixel scroll offsets must not flicker the fade at the very end of the content. */
const EDGE_EPSILON = 2;
const FADE_PX = 32;

export function scrollEdges(position: number, viewport: number, content: number): ScrollEdges {
  return { start: position > EDGE_EPSILON, end: position + viewport < content - EDGE_EPSILON };
}

/** CSS mask for the given edges; undefined when everything fits (no mask, no compositing cost). */
export function fadeMask(axis: ScrollAxis, edges: ScrollEdges, px = FADE_PX): string | undefined {
  if (!edges.start && !edges.end) return undefined;
  const direction = axis === "y" ? "to bottom" : "to right";
  const head = edges.start ? `transparent, black ${px}px` : "black";
  const tail = edges.end ? `black calc(100% - ${px}px), transparent` : "black";
  return `linear-gradient(${direction}, ${head}, ${tail})`;
}

export function useScrollFade<T extends HTMLElement>(axis: ScrollAxis, fadePx = FADE_PX): { ref: RefObject<T | null>; edges: ScrollEdges; style: CSSProperties } {
  const ref = useRef<T>(null);
  const [edges, setEdges] = useState<ScrollEdges>({ start: false, end: false });

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const measure = () => {
      const next = axis === "y"
        ? scrollEdges(el.scrollTop, el.clientHeight, el.scrollHeight)
        : scrollEdges(el.scrollLeft, el.clientWidth, el.scrollWidth);
      setEdges((prev) => (prev.start === next.start && prev.end === next.end ? prev : next));
    };
    measure();
    el.addEventListener("scroll", measure, { passive: true });
    window.addEventListener("resize", measure);
    let observer: ResizeObserver | null = null;
    if (typeof ResizeObserver !== "undefined") {
      observer = new ResizeObserver(measure);
      observer.observe(el);
      // The scroller keeps its size when tabs or filters change the content: watch the content too.
      if (el.firstElementChild) observer.observe(el.firstElementChild);
    }
    return () => {
      el.removeEventListener("scroll", measure);
      window.removeEventListener("resize", measure);
      observer?.disconnect();
    };
  }, [axis]);

  const mask = fadeMask(axis, edges, fadePx);
  return { ref, edges, style: mask ? { maskImage: mask, WebkitMaskImage: mask } : {} };
}
