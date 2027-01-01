export type ResizeEdge = "n" | "s" | "e" | "w" | "ne" | "nw" | "se" | "sw";

export interface SpatialRect {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface SnapGuide {
  orientation: "vertical" | "horizontal";
  pos: number;
  start: number;
  end: number;
}

export interface SnapResult {
  rect: SpatialRect;
  guides: SnapGuide[];
  modeLabel?: string;
}

export interface MoveSnapOptions {
  snapEnabled?: boolean;
  bypassSnap?: boolean;
  minVisibleTop?: number;
  threshold?: number;
}

export interface ResizeSnapOptions {
  snapEnabled?: boolean;
  bypassSnap?: boolean;
  minWidth?: number;
  minHeight?: number;
  threshold?: number;
}

const DEFAULT_SNAP_THRESHOLD = 8;

export function createRafScheduler() {
  let rafId: number | null = null;
  let pendingFn: (() => void) | null = null;

  const schedule = (fn: () => void) => {
    pendingFn = fn;
    if (rafId !== null) return;
    if (typeof window !== "undefined" && typeof window.requestAnimationFrame === "function") {
      rafId = window.requestAnimationFrame(() => {
        rafId = null;
        const next = pendingFn;
        pendingFn = null;
        next?.();
      });
    } else {
      const next = pendingFn;
      pendingFn = null;
      next?.();
    }
  };

  const flush = () => {
    if (rafId !== null && typeof window !== "undefined" && typeof window.cancelAnimationFrame === "function") {
      window.cancelAnimationFrame(rafId);
      rafId = null;
    }
    const next = pendingFn;
    pendingFn = null;
    next?.();
  };

  const cancel = () => {
    if (rafId !== null && typeof window !== "undefined" && typeof window.cancelAnimationFrame === "function") {
      window.cancelAnimationFrame(rafId);
    }
    rafId = null;
    pendingFn = null;
  };

  return { schedule, flush, cancel };
}

function clampMoveRect(
  rect: SpatialRect,
  stageW: number,
  stageH: number,
  minVisibleTop: number,
): SpatialRect {
  const w = Math.max(40, Math.min(Math.round(rect.width), Math.max(40, stageW)));
  const h = Math.max(40, Math.min(Math.round(rect.height), Math.max(40, stageH)));
  const maxX = Math.max(0, stageW - w);
  const maxY = Math.max(minVisibleTop, stageH - h);
  return {
    x: Math.round(Math.max(0, Math.min(maxX, rect.x))),
    y: Math.round(Math.max(minVisibleTop, Math.min(maxY, rect.y))),
    width: w,
    height: h,
  };
}

export function computeSnappedMoveRect(
  rect: SpatialRect,
  stageW: number,
  stageH: number,
  others: SpatialRect[],
  opts: MoveSnapOptions = {},
): SnapResult {
  const minVisibleTop = opts.minVisibleTop ?? 0;
  const threshold = opts.threshold ?? DEFAULT_SNAP_THRESHOLD;
  const clamped = clampMoveRect(rect, stageW, stageH, minVisibleTop);

  if (!opts.snapEnabled || opts.bypassSnap) {
    return {
      rect: clamped,
      guides: [],
      modeLabel: opts.bypassSnap ? "Free" : undefined,
    };
  }

  let nextX = clamped.x;
  let nextY = clamped.y;
  const guides: SnapGuide[] = [];

  const xTargets: Array<{ pos: number; start: number; end: number }> = [
    { pos: 0, start: 0, end: stageH },
    { pos: Math.round(stageW / 2), start: 0, end: stageH },
    { pos: stageW, start: 0, end: stageH },
  ];
  const yTargets: Array<{ pos: number; start: number; end: number }> = [
    { pos: minVisibleTop, start: 0, end: stageW },
    { pos: Math.round(stageH / 2), start: 0, end: stageW },
    { pos: stageH, start: 0, end: stageW },
  ];

  for (const o of others) {
    const startY = Math.min(clamped.y, o.y);
    const endY = Math.max(clamped.y + clamped.height, o.y + o.height);
    xTargets.push({ pos: o.x, start: startY, end: endY });
    xTargets.push({ pos: o.x + o.width, start: startY, end: endY });
    xTargets.push({ pos: o.x + Math.round(o.width / 2), start: startY, end: endY });

    const startX = Math.min(clamped.x, o.x);
    const endX = Math.max(clamped.x + clamped.width, o.x + o.width);
    yTargets.push({ pos: o.y, start: startX, end: endX });
    yTargets.push({ pos: o.y + o.height, start: startX, end: endX });
    yTargets.push({ pos: o.y + Math.round(o.height / 2), start: startX, end: endX });
  }

  // Vertical alignment (left edge, center, right edge)
  let bestDx = threshold + 1;
  let bestXGuide: SnapGuide | null = null;
  for (const tgt of xTargets) {
    for (const anchor of [clamped.x, clamped.x + Math.round(clamped.width / 2), clamped.x + clamped.width]) {
      const diff = tgt.pos - anchor;
      if (Math.abs(diff) <= threshold && Math.abs(diff) < Math.abs(bestDx)) {
        bestDx = diff;
        bestXGuide = { orientation: "vertical", pos: tgt.pos, start: tgt.start, end: tgt.end };
      }
    }
  }
  if (bestXGuide) {
    nextX = clamped.x + bestDx;
    guides.push(bestXGuide);
  }

  // Horizontal alignment (top edge, center, bottom edge)
  let bestDy = threshold + 1;
  let bestYGuide: SnapGuide | null = null;
  for (const tgt of yTargets) {
    for (const anchor of [clamped.y, clamped.y + Math.round(clamped.height / 2), clamped.y + clamped.height]) {
      const diff = tgt.pos - anchor;
      if (Math.abs(diff) <= threshold && Math.abs(diff) < Math.abs(bestDy)) {
        bestDy = diff;
        bestYGuide = { orientation: "horizontal", pos: tgt.pos, start: tgt.start, end: tgt.end };
      }
    }
  }
  if (bestYGuide) {
    nextY = clamped.y + bestDy;
    guides.push(bestYGuide);
  }

  return {
    rect: clampMoveRect({ ...clamped, x: nextX, y: nextY }, stageW, stageH, minVisibleTop),
    guides,
    modeLabel: guides.length > 0 ? "Snap" : undefined,
  };
}

export function computeSnappedResizeRect(
  origin: SpatialRect,
  dx: number,
  dy: number,
  edge: ResizeEdge,
  stageW: number,
  stageH: number,
  others: SpatialRect[],
  opts: ResizeSnapOptions = {},
): SnapResult {
  const minW = Math.max(80, opts.minWidth ?? 160);
  const minH = Math.max(60, opts.minHeight ?? 120);
  const threshold = opts.threshold ?? DEFAULT_SNAP_THRESHOLD;

  let left = origin.x;
  let top = origin.y;
  let right = origin.x + origin.width;
  let bottom = origin.y + origin.height;

  const hasW = edge.includes("w");
  const hasE = edge.includes("e");
  const hasN = edge.includes("n");
  const hasS = edge.includes("s");

  if (hasW) {
    left = Math.min(right - minW, Math.max(0, origin.x + dx));
  }
  if (hasE) {
    right = Math.max(left + minW, Math.min(stageW, origin.x + origin.width + dx));
  }
  if (hasN) {
    top = Math.min(bottom - minH, Math.max(0, origin.y + dy));
  }
  if (hasS) {
    bottom = Math.max(top + minH, Math.min(stageH, origin.y + origin.height + dy));
  }

  const guides: SnapGuide[] = [];
  if (opts.snapEnabled && !opts.bypassSnap) {
    const xEdges = [0, stageW, ...others.flatMap((o) => [o.x, o.x + o.width])];
    const yEdges = [0, stageH, ...others.flatMap((o) => [o.y, o.y + o.height])];

    if (hasE) {
      const snap = xEdges.find((target) => Math.abs(target - right) <= threshold && target - left >= minW);
      if (snap !== undefined) {
        right = snap;
        guides.push({ orientation: "vertical", pos: snap, start: 0, end: stageH });
      }
    } else if (hasW) {
      const snap = xEdges.find((target) => Math.abs(target - left) <= threshold && right - target >= minW);
      if (snap !== undefined) {
        left = snap;
        guides.push({ orientation: "vertical", pos: snap, start: 0, end: stageH });
      }
    }

    if (hasS) {
      const snap = yEdges.find((target) => Math.abs(target - bottom) <= threshold && target - top >= minH);
      if (snap !== undefined) {
        bottom = snap;
        guides.push({ orientation: "horizontal", pos: snap, start: 0, end: stageW });
      }
    } else if (hasN) {
      const snap = yEdges.find((target) => Math.abs(target - top) <= threshold && bottom - target >= minH);
      if (snap !== undefined) {
        top = snap;
        guides.push({ orientation: "horizontal", pos: snap, start: 0, end: stageW });
      }
    }
  }

  return {
    rect: {
      x: Math.round(left),
      y: Math.round(top),
      width: Math.max(minW, Math.round(right - left)),
      height: Math.max(minH, Math.round(bottom - top)),
    },
    guides,
    modeLabel: opts.bypassSnap ? "Free" : guides.length > 0 ? "Snap" : undefined,
  };
}

export function renderGuidesIntoContainer(container: HTMLElement | null, guides: SnapGuide[]): void {
  if (!container) return;
  if (guides.length === 0) {
    container.replaceChildren();
    return;
  }
  const nodes: HTMLElement[] = [];
  for (const guide of guides) {
    const line = document.createElement("div");
    line.style.position = "absolute";
    line.style.pointerEvents = "none";
    line.style.background = "rgba(56, 189, 248, 0.72)";
    if (guide.orientation === "vertical") {
      line.style.left = `${Math.round(guide.pos)}px`;
      line.style.top = `${Math.round(guide.start)}px`;
      line.style.width = "1px";
      line.style.height = `${Math.max(1, Math.round(guide.end - guide.start))}px`;
    } else {
      line.style.left = `${Math.round(guide.start)}px`;
      line.style.top = `${Math.round(guide.pos)}px`;
      line.style.height = "1px";
      line.style.width = `${Math.max(1, Math.round(guide.end - guide.start))}px`;
    }
    nodes.push(line);
  }
  container.replaceChildren(...nodes);
}
