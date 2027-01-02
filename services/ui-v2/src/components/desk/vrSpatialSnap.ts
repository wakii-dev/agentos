export interface SpatialRect {
  x: number;
  y: number;
  width: number;
  height: number;
}

export type ResizeEdge = "e" | "w" | "s" | "sw" | "se" | "n" | "nw" | "ne";

export interface SnapGuide {
  orientation: "v" | "h";
  kind: "edge" | "center" | "gap";
  pos: number;
  start?: number;
  end?: number;
}

export interface SnapOptions {
  snapEnabled: boolean;
  bypassSnap?: boolean;
  minVisibleTop?: number;
  minWidth?: number;
  minHeight?: number;
  threshold?: number;
  grid?: number;
  gutter?: number;
}

export interface SnapResult {
  rect: SpatialRect;
  guides: SnapGuide[];
  snappedX: boolean;
  snappedY: boolean;
  modeLabel?: string;
}

const DEFAULT_THRESHOLD = 10;
const DEFAULT_GRID = 16;
const DEFAULT_GUTTER = 16;

function roundToGrid(val: number, grid: number): number {
  return Math.round(val / grid) * grid;
}

function clampMoveRect(rect: SpatialRect, stageW: number, stageH: number, minVisibleTop: number): SpatialRect {
  const maxX = Math.max(0, stageW - rect.width);
  const maxY = Math.max(minVisibleTop, stageH - 40);
  return {
    x: Math.max(0, Math.min(maxX, Math.round(rect.x))),
    y: Math.max(minVisibleTop, Math.min(maxY, Math.round(rect.y))),
    width: Math.round(rect.width),
    height: Math.round(rect.height),
  };
}

interface AxisCandidate {
  value: number;
  dist: number;
  guide: SnapGuide;
}

function findBestCandidate(
  target: number,
  candidates: Array<{ targetValue: number; guidePos: number; kind: SnapGuide["kind"]; start?: number; end?: number }>,
  orientation: "v" | "h",
  threshold: number,
): AxisCandidate | null {
  let best: AxisCandidate | null = null;
  for (const c of candidates) {
    const dist = Math.abs(target - c.targetValue);
    if (dist <= threshold && (!best || dist < best.dist)) {
      best = {
        value: c.targetValue,
        dist,
        guide: {
          orientation,
          kind: c.kind,
          pos: c.guidePos,
          start: c.start,
          end: c.end,
        },
      };
    }
  }
  return best;
}

export function computeSnappedMoveRect(
  rect: SpatialRect,
  stageW: number,
  stageH: number,
  others: SpatialRect[],
  opts: SnapOptions,
): SnapResult {
  const minTop = opts.minVisibleTop ?? 0;
  const threshold = opts.threshold ?? DEFAULT_THRESHOLD;
  const grid = opts.grid ?? DEFAULT_GRID;
  const gutter = opts.gutter ?? DEFAULT_GUTTER;

  if (!opts.snapEnabled || opts.bypassSnap) {
    return {
      rect: clampMoveRect(rect, stageW, stageH, minTop),
      guides: [],
      snappedX: false,
      snappedY: false,
      modeLabel: opts.bypassSnap ? "Tự do (Alt)" : undefined,
    };
  }

  const xCandidates: Array<{ targetValue: number; guidePos: number; kind: SnapGuide["kind"]; start?: number; end?: number }> = [];
  const yCandidates: Array<{ targetValue: number; guidePos: number; kind: SnapGuide["kind"]; start?: number; end?: number }> = [];

  for (const o of others) {
    const spanYStart = Math.min(rect.y, o.y);
    const spanYEnd = Math.max(rect.y + rect.height, o.y + o.height);
    const spanXStart = Math.min(rect.x, o.x);
    const spanXEnd = Math.max(rect.x + rect.width, o.x + o.width);

    // Left edge aligns with sibling edges or sibling + gutter
    xCandidates.push(
      { targetValue: o.x, guidePos: o.x, kind: "edge", start: spanYStart, end: spanYEnd },
      { targetValue: o.x + o.width, guidePos: o.x + o.width, kind: "edge", start: spanYStart, end: spanYEnd },
      { targetValue: o.x + o.width + gutter, guidePos: o.x + o.width + gutter, kind: "gap", start: spanYStart, end: spanYEnd },
      // Right edge aligns with sibling edges or sibling - gutter
      { targetValue: o.x - rect.width, guidePos: o.x, kind: "edge", start: spanYStart, end: spanYEnd },
      { targetValue: o.x - rect.width - gutter, guidePos: o.x - gutter, kind: "gap", start: spanYStart, end: spanYEnd },
      { targetValue: o.x + o.width - rect.width, guidePos: o.x + o.width, kind: "edge", start: spanYStart, end: spanYEnd },
      // Center X
      { targetValue: o.x + o.width / 2 - rect.width / 2, guidePos: Math.round(o.x + o.width / 2), kind: "center", start: spanYStart, end: spanYEnd },
    );

    // Top edge aligns with sibling edges or sibling + gutter
    yCandidates.push(
      { targetValue: o.y, guidePos: o.y, kind: "edge", start: spanXStart, end: spanXEnd },
      { targetValue: o.y + o.height, guidePos: o.y + o.height, kind: "edge", start: spanXStart, end: spanXEnd },
      { targetValue: o.y + o.height + gutter, guidePos: o.y + o.height + gutter, kind: "gap", start: spanXStart, end: spanXEnd },
      // Bottom edge aligns with sibling edges or sibling - gutter
      { targetValue: o.y - rect.height, guidePos: o.y, kind: "edge", start: spanXStart, end: spanXEnd },
      { targetValue: o.y - rect.height - gutter, guidePos: o.y - gutter, kind: "gap", start: spanXStart, end: spanXEnd },
      { targetValue: o.y + o.height - rect.height, guidePos: o.y + o.height, kind: "edge", start: spanXStart, end: spanXEnd },
      // Center Y
      { targetValue: o.y + o.height / 2 - rect.height / 2, guidePos: Math.round(o.y + o.height / 2), kind: "center", start: spanXStart, end: spanXEnd },
    );
  }

  const bestX = findBestCandidate(rect.x, xCandidates, "v", threshold);
  const bestY = findBestCandidate(rect.y, yCandidates, "h", threshold);

  const guides: SnapGuide[] = [];
  let nextX = rect.x;
  let nextY = rect.y;
  let snappedX = false;
  let snappedY = false;

  if (bestX) {
    nextX = bestX.value;
    snappedX = true;
    guides.push(bestX.guide);
  } else {
    nextX = roundToGrid(rect.x, grid);
  }

  if (bestY) {
    nextY = bestY.value;
    snappedY = true;
    guides.push(bestY.guide);
  } else {
    nextY = roundToGrid(rect.y, grid);
  }

  const clamped = clampMoveRect(
    { x: nextX, y: nextY, width: rect.width, height: rect.height },
    stageW,
    stageH,
    minTop,
  );

  return {
    rect: clamped,
    guides,
    snappedX,
    snappedY,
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
  opts: SnapOptions,
): SnapResult {
  const minW = opts.minWidth ?? 220;
  const minH = opts.minHeight ?? 160;
  const minTop = opts.minVisibleTop ?? 0;
  const threshold = opts.threshold ?? DEFAULT_THRESHOLD;
  const grid = opts.grid ?? DEFAULT_GRID;
  const gutter = opts.gutter ?? DEFAULT_GUTTER;

  const hasW = edge.includes("w");
  const hasE = edge.includes("e");
  const hasN = edge.includes("n");
  const hasS = edge.includes("s");

  let left = origin.x;
  let top = origin.y;
  let right = origin.x + origin.width;
  let bottom = origin.y + origin.height;

  if (hasE) right = origin.x + origin.width + dx;
  if (hasW) left = origin.x + dx;
  if (hasS) bottom = origin.y + origin.height + dy;
  if (hasN) top = origin.y + dy;

  // Enforce minimums while preserving anchor edge
  if (hasW && right - left < minW) left = right - minW;
  if (hasE && right - left < minW) right = left + minW;
  if (hasN && bottom - top < minH) top = bottom - minH;
  if (hasS && bottom - top < minH) bottom = top + minH;

  // Clamp to stage boundaries
  if (left < 0) {
    left = 0;
    if (hasE && right - left < minW) right = Math.min(stageW, minW);
  }
  if (right > stageW) {
    right = stageW;
    if (hasW && right - left < minW) left = Math.max(0, right - minW);
  }
  if (top < minTop) {
    top = minTop;
    if (hasS && bottom - top < minH) bottom = Math.min(stageH, top + minH);
  }
  if (bottom > stageH) {
    bottom = stageH;
    if (hasN && bottom - top < minH) top = Math.max(minTop, bottom - minH);
  }

  if (!opts.snapEnabled || opts.bypassSnap) {
    return {
      rect: {
        x: Math.round(left),
        y: Math.round(top),
        width: Math.max(minW, Math.round(right - left)),
        height: Math.max(minH, Math.round(bottom - top)),
      },
      guides: [],
      snappedX: false,
      snappedY: false,
      modeLabel: opts.bypassSnap ? "Tự do (Alt)" : undefined,
    };
  }

  const guides: SnapGuide[] = [];
  let snappedX = false;
  let snappedY = false;

  if (hasE || hasW) {
    const targetEdge = hasE ? right : left;
    const xCands: Array<{ targetValue: number; guidePos: number; kind: SnapGuide["kind"]; start?: number; end?: number }> = [];
    for (const o of others) {
      const spanYStart = Math.min(top, o.y);
      const spanYEnd = Math.max(bottom, o.y + o.height);
      xCands.push(
        { targetValue: o.x, guidePos: o.x, kind: "edge", start: spanYStart, end: spanYEnd },
        { targetValue: o.x + o.width, guidePos: o.x + o.width, kind: "edge", start: spanYStart, end: spanYEnd },
        { targetValue: hasE ? o.x - gutter : o.x + o.width + gutter, guidePos: hasE ? o.x - gutter : o.x + o.width + gutter, kind: "gap", start: spanYStart, end: spanYEnd },
      );
    }
    const bestX = findBestCandidate(targetEdge, xCands, "v", threshold);
    if (bestX) {
      if (hasE && bestX.value - left >= minW && bestX.value <= stageW) {
        right = bestX.value;
        snappedX = true;
        guides.push(bestX.guide);
      } else if (hasW && right - bestX.value >= minW && bestX.value >= 0) {
        left = bestX.value;
        snappedX = true;
        guides.push(bestX.guide);
      }
    } else {
      if (hasE) {
        const snappedRight = Math.min(stageW, Math.max(left + minW, roundToGrid(right, grid)));
        right = snappedRight;
      } else if (hasW) {
        const snappedLeft = Math.max(0, Math.min(right - minW, roundToGrid(left, grid)));
        left = snappedLeft;
      }
    }
  }

  if (hasS || hasN) {
    const targetEdge = hasS ? bottom : top;
    const yCands: Array<{ targetValue: number; guidePos: number; kind: SnapGuide["kind"]; start?: number; end?: number }> = [];
    for (const o of others) {
      const spanXStart = Math.min(left, o.x);
      const spanXEnd = Math.max(right, o.x + o.width);
      yCands.push(
        { targetValue: o.y, guidePos: o.y, kind: "edge", start: spanXStart, end: spanXEnd },
        { targetValue: o.y + o.height, guidePos: o.y + o.height, kind: "edge", start: spanXStart, end: spanXEnd },
        { targetValue: hasS ? o.y - gutter : o.y + o.height + gutter, guidePos: hasS ? o.y - gutter : o.y + o.height + gutter, kind: "gap", start: spanXStart, end: spanXEnd },
      );
    }
    const bestY = findBestCandidate(targetEdge, yCands, "h", threshold);
    if (bestY) {
      if (hasS && bestY.value - top >= minH && bestY.value <= stageH) {
        bottom = bestY.value;
        snappedY = true;
        guides.push(bestY.guide);
      } else if (hasN && bottom - bestY.value >= minH && bestY.value >= minTop) {
        top = bestY.value;
        snappedY = true;
        guides.push(bestY.guide);
      }
    } else {
      if (hasS) {
        const snappedBottom = Math.min(stageH, Math.max(top + minH, roundToGrid(bottom, grid)));
        bottom = snappedBottom;
      } else if (hasN) {
        const snappedTop = Math.max(minTop, Math.min(bottom - minH, roundToGrid(top, grid)));
        top = snappedTop;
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
    snappedX,
    snappedY,
  };
}

export interface RafScheduler {
  schedule: (fn: () => void) => void;
  flush: () => void;
  cancel: () => void;
}

export function createRafScheduler(): RafScheduler {
  let rafId: number | null = null;
  let pendingFn: (() => void) | null = null;

  return {
    schedule(fn: () => void) {
      pendingFn = fn;
      if (rafId !== null) return;
      rafId = window.requestAnimationFrame(() => {
        rafId = null;
        const run = pendingFn;
        pendingFn = null;
        run?.();
      });
    },
    flush() {
      if (rafId !== null) {
        window.cancelAnimationFrame(rafId);
        rafId = null;
      }
      const run = pendingFn;
      pendingFn = null;
      run?.();
    },
    cancel() {
      if (rafId !== null) {
        window.cancelAnimationFrame(rafId);
        rafId = null;
      }
      pendingFn = null;
    },
  };
}

export function renderGuidesIntoContainer(container: HTMLElement | null, guides: SnapGuide[]): void {
  if (!container) return;
  container.innerHTML = "";
  for (const g of guides) {
    const el = document.createElement("div");
    const kindClass = g.kind === "center" ? " is-center" : g.kind === "gap" ? " is-gap" : "";
    if (g.orientation === "v") {
      el.className = `vr-snap-guide-v${kindClass}`;
      el.style.left = `${g.pos}px`;
      if (typeof g.start === "number" && typeof g.end === "number") {
        el.style.top = `${g.start}px`;
        el.style.height = `${Math.max(1, g.end - g.start)}px`;
      } else {
        el.style.top = "0px";
        el.style.bottom = "0px";
      }
    } else {
      el.className = `vr-snap-guide-h${kindClass}`;
      el.style.top = `${g.pos}px`;
      if (typeof g.start === "number" && typeof g.end === "number") {
        el.style.left = `${g.start}px`;
        el.style.width = `${Math.max(1, g.end - g.start)}px`;
      } else {
        el.style.left = "0px";
        el.style.right = "0px";
      }
    }
    container.appendChild(el);
  }
}
