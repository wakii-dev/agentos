import { GRID_SNAP_PX, snapToGrid } from "./vrDeskTools";

export interface SpatialRect {
  x: number;
  y: number;
  width: number;
  height: number;
}

export type ResizeEdge = "se" | "e" | "s" | "w" | "sw";

export interface AlignmentGuide {
  orientation: "v" | "h";
  pos: number;
  start: number;
  end: number;
  kind: "edge" | "center" | "gap";
}

export interface SnapResult {
  rect: SpatialRect;
  guides: AlignmentGuide[];
  snappedX: boolean;
  snappedY: boolean;
  modeLabel?: string;
}

export interface SnapOptions {
  snapEnabled: boolean;
  bypassSnap?: boolean;
  gridSize?: number;
  threshold?: number;
  gap?: number;
  bottomReserve?: number;
  minWidth?: number;
  minHeight?: number;
  minVisibleTop?: number;
}

interface AxisTarget {
  pos: number;
  start: number;
  end: number;
  kind: "edge" | "center" | "gap";
}

function collectVerticalTargets(stageW: number, stageH: number, others: SpatialRect[], gap: number): AxisTarget[] {
  const targets: AxisTarget[] = [
    { pos: 0, start: 0, end: stageH, kind: "edge" },
    { pos: gap, start: 0, end: stageH, kind: "edge" },
    { pos: Math.round(stageW / 2), start: 0, end: stageH, kind: "center" },
    { pos: stageW - gap, start: 0, end: stageH, kind: "edge" },
    { pos: stageW, start: 0, end: stageH, kind: "edge" },
  ];
  for (const r of others) {
    const start = Math.max(0, r.y);
    const end = Math.min(stageH, r.y + r.height);
    targets.push(
      { pos: r.x, start, end, kind: "edge" },
      { pos: r.x + r.width, start, end, kind: "edge" },
      { pos: Math.round(r.x + r.width / 2), start, end, kind: "center" },
      { pos: r.x + r.width + gap, start, end, kind: "gap" },
      { pos: r.x - gap, start, end, kind: "gap" },
    );
  }
  return targets;
}

function collectHorizontalTargets(stageW: number, usableH: number, others: SpatialRect[], gap: number): AxisTarget[] {
  const targets: AxisTarget[] = [
    { pos: 0, start: 0, end: stageW, kind: "edge" },
    { pos: gap, start: 0, end: stageW, kind: "edge" },
    { pos: Math.round(usableH / 2), start: 0, end: stageW, kind: "center" },
    { pos: usableH - gap, start: 0, end: stageW, kind: "edge" },
    { pos: usableH, start: 0, end: stageW, kind: "edge" },
  ];
  for (const r of others) {
    const start = Math.max(0, r.x);
    const end = Math.min(stageW, r.x + r.width);
    targets.push(
      { pos: r.y, start, end, kind: "edge" },
      { pos: r.y + r.height, start, end, kind: "edge" },
      { pos: Math.round(r.y + r.height / 2), start, end, kind: "center" },
      { pos: r.y + r.height + gap, start, end, kind: "gap" },
      { pos: r.y - gap, start, end, kind: "gap" },
    );
  }
  return targets;
}

function findBestSnap(
  candidates: Array<{ value: number; applyOffset: (targetPos: number) => number }>,
  targets: AxisTarget[],
  threshold: number,
): { snappedPos: number; appliedValue: number; target: AxisTarget } | null {
  let best: { dist: number; snappedPos: number; appliedValue: number; target: AxisTarget } | null = null;
  for (const c of candidates) {
    for (const t of targets) {
      const dist = Math.abs(c.value - t.pos);
      if (dist <= threshold && (!best || dist < best.dist)) {
        best = {
          dist,
          snappedPos: t.pos,
          appliedValue: c.applyOffset(t.pos),
          target: t,
        };
      }
    }
  }
  return best;
}

function kindToLabel(kind?: "edge" | "center" | "gap"): string | undefined {
  if (kind === "center") return "Căn giữa";
  if (kind === "gap") return "Cách đều 16px";
  if (kind === "edge") return "Căn cạnh";
  return undefined;
}

export function computeSnappedMoveRect(
  candidate: SpatialRect,
  stageWidth: number,
  stageHeight: number,
  otherRects: SpatialRect[],
  opts: SnapOptions,
): SnapResult {
  const grid = opts.gridSize ?? GRID_SNAP_PX;
  const threshold = opts.threshold ?? 10;
  const gap = opts.gap ?? GRID_SNAP_PX;
  const bottomReserve = opts.bottomReserve ?? 68;
  const minVisibleTop = opts.minVisibleTop ?? 80;
  const safeW = Math.max(320, stageWidth);
  const usableH = Math.max(300, stageHeight - bottomReserve);

  const clampX = (x: number) => Math.max(0, Math.min(Math.max(0, safeW - candidate.width), x));
  const clampY = (y: number) => Math.max(0, Math.min(Math.max(0, usableH - minVisibleTop), y));

  if (!opts.snapEnabled || opts.bypassSnap) {
    return {
      rect: {
        x: Math.round(clampX(candidate.x)),
        y: Math.round(clampY(candidate.y)),
        width: Math.round(candidate.width),
        height: Math.round(candidate.height),
      },
      guides: [],
      snappedX: false,
      snappedY: false,
      modeLabel: opts.bypassSnap ? "Tự do (Alt)" : undefined,
    };
  }

  const guides: AlignmentGuide[] = [];
  let nextX = clampX(candidate.x);
  let nextY = clampY(candidate.y);
  let snappedX = false;
  let snappedY = false;
  let xKind: AlignmentGuide["kind"] | undefined;
  let yKind: AlignmentGuide["kind"] | undefined;

  const vTargets = collectVerticalTargets(safeW, usableH, otherRects, gap);
  const bestX = findBestSnap(
    [
      { value: nextX, applyOffset: (p) => p },
      { value: nextX + candidate.width, applyOffset: (p) => p - candidate.width },
      { value: nextX + candidate.width / 2, applyOffset: (p) => p - candidate.width / 2 },
    ],
    vTargets,
    threshold,
  );

  if (bestX) {
    const clamped = clampX(bestX.appliedValue);
    if (Math.abs(clamped - bestX.appliedValue) < 1) {
      nextX = Math.round(clamped);
      snappedX = true;
      xKind = bestX.target.kind;
      guides.push({
        orientation: "v",
        pos: bestX.snappedPos,
        start: Math.min(bestX.target.start, nextY),
        end: Math.max(bestX.target.end, nextY + candidate.height),
        kind: bestX.target.kind,
      });
    }
  } else {
    nextX = Math.round(clampX(snapToGrid(nextX, true, grid)));
  }

  const hTargets = collectHorizontalTargets(safeW, usableH, otherRects, gap);
  const bestY = findBestSnap(
    [
      { value: nextY, applyOffset: (p) => p },
      { value: nextY + candidate.height, applyOffset: (p) => p - candidate.height },
      { value: nextY + candidate.height / 2, applyOffset: (p) => p - candidate.height / 2 },
    ],
    hTargets,
    threshold,
  );

  if (bestY) {
    const clamped = clampY(bestY.appliedValue);
    if (Math.abs(clamped - bestY.appliedValue) < 1) {
      nextY = Math.round(clamped);
      snappedY = true;
      yKind = bestY.target.kind;
      guides.push({
        orientation: "h",
        pos: bestY.snappedPos,
        start: Math.min(bestY.target.start, nextX),
        end: Math.max(bestY.target.end, nextX + candidate.width),
        kind: bestY.target.kind,
      });
    }
  } else {
    nextY = Math.round(clampY(snapToGrid(nextY, true, grid)));
  }

  return {
    rect: {
      x: nextX,
      y: nextY,
      width: Math.round(candidate.width),
      height: Math.round(candidate.height),
    },
    guides,
    snappedX,
    snappedY,
    modeLabel: kindToLabel(xKind ?? yKind) ?? "Bắt lưới 16px",
  };
}

export function computeSnappedResizeRect(
  origin: SpatialRect,
  dx: number,
  dy: number,
  edge: ResizeEdge,
  stageWidth: number,
  stageHeight: number,
  otherRects: SpatialRect[],
  opts: SnapOptions,
): SnapResult {
  const grid = opts.gridSize ?? GRID_SNAP_PX;
  const threshold = opts.threshold ?? 10;
  const gap = opts.gap ?? GRID_SNAP_PX;
  const bottomReserve = opts.bottomReserve ?? 68;
  const safeW = Math.max(320, stageWidth);
  const usableH = Math.max(300, stageHeight - bottomReserve);
  const minW = Math.min(opts.minWidth ?? 260, safeW - 16);
  const minH = Math.min(opts.minHeight ?? 210, usableH - 16);

  const resizeRight = edge === "e" || edge === "se";
  const resizeLeft = edge === "w" || edge === "sw";
  const resizeBottom = edge === "s" || edge === "se" || edge === "sw";

  let x = origin.x;
  let y = origin.y;
  let right = origin.x + origin.width;
  let bottom = origin.y + origin.height;

  const guides: AlignmentGuide[] = [];
  let snappedX = false;
  let snappedY = false;
  let labelKind: AlignmentGuide["kind"] | undefined;
  const shouldSnap = opts.snapEnabled && !opts.bypassSnap;

  if (resizeRight) {
    right = Math.max(origin.x + minW, Math.min(safeW, origin.x + origin.width + dx));
    if (shouldSnap) {
      const vTargets = collectVerticalTargets(safeW, usableH, otherRects, gap);
      const hit = findBestSnap([{ value: right, applyOffset: (p) => p }], vTargets, threshold);
      if (hit && hit.appliedValue >= origin.x + minW && hit.appliedValue <= safeW) {
        right = hit.appliedValue;
        snappedX = true;
        labelKind = hit.target.kind;
        guides.push({
          orientation: "v",
          pos: hit.snappedPos,
          start: Math.min(hit.target.start, origin.y),
          end: Math.max(hit.target.end, origin.y + origin.height),
          kind: hit.target.kind,
        });
      } else {
        const snappedW = snapToGrid(right - origin.x, true, grid);
        right = Math.max(origin.x + minW, Math.min(safeW, origin.x + snappedW));
      }
    }
  }

  if (resizeLeft) {
    const fixedRight = origin.x + origin.width;
    x = Math.max(0, Math.min(fixedRight - minW, origin.x + dx));
    if (shouldSnap) {
      const vTargets = collectVerticalTargets(safeW, usableH, otherRects, gap);
      const hit = findBestSnap([{ value: x, applyOffset: (p) => p }], vTargets, threshold);
      if (hit && hit.appliedValue >= 0 && hit.appliedValue <= fixedRight - minW) {
        x = hit.appliedValue;
        snappedX = true;
        labelKind = hit.target.kind;
        guides.push({
          orientation: "v",
          pos: hit.snappedPos,
          start: Math.min(hit.target.start, origin.y),
          end: Math.max(hit.target.end, origin.y + origin.height),
          kind: hit.target.kind,
        });
      } else {
        const snappedX = snapToGrid(x, true, grid);
        x = Math.max(0, Math.min(fixedRight - minW, snappedX));
      }
    }
    right = fixedRight;
  }

  if (resizeBottom) {
    bottom = Math.max(origin.y + minH, Math.min(usableH, origin.y + origin.height + dy));
    if (shouldSnap) {
      const hTargets = collectHorizontalTargets(safeW, usableH, otherRects, gap);
      const hit = findBestSnap([{ value: bottom, applyOffset: (p) => p }], hTargets, threshold);
      if (hit && hit.appliedValue >= origin.y + minH && hit.appliedValue <= usableH) {
        bottom = hit.appliedValue;
        snappedY = true;
        labelKind = labelKind ?? hit.target.kind;
        guides.push({
          orientation: "h",
          pos: hit.snappedPos,
          start: Math.min(hit.target.start, x),
          end: Math.max(hit.target.end, right),
          kind: hit.target.kind,
        });
      } else {
        const snappedH = snapToGrid(bottom - origin.y, true, grid);
        bottom = Math.max(origin.y + minH, Math.min(usableH, origin.y + snappedH));
      }
    }
  }

  return {
    rect: {
      x: Math.round(x),
      y: Math.round(y),
      width: Math.round(right - x),
      height: Math.round(bottom - y),
    },
    guides,
    snappedX,
    snappedY,
    modeLabel: opts.bypassSnap ? "Tự do (Alt)" : kindToLabel(labelKind) ?? (opts.snapEnabled ? "Bắt lưới 16px" : undefined),
  };
}

export function createRafScheduler() {
  let rafId: number | null = null;
  let pending: (() => void) | null = null;

  return {
    schedule(fn: () => void) {
      pending = fn;
      if (rafId !== null) return;
      if (typeof window !== "undefined" && typeof window.requestAnimationFrame === "function") {
        rafId = window.requestAnimationFrame(() => {
          rafId = null;
          const run = pending;
          pending = null;
          run?.();
        });
      } else {
        const run = pending;
        pending = null;
        run?.();
      }
    },
    flush() {
      if (rafId !== null && typeof window !== "undefined" && typeof window.cancelAnimationFrame === "function") {
        window.cancelAnimationFrame(rafId);
      }
      rafId = null;
      const run = pending;
      pending = null;
      run?.();
    },
    cancel() {
      if (rafId !== null && typeof window !== "undefined" && typeof window.cancelAnimationFrame === "function") {
        window.cancelAnimationFrame(rafId);
      }
      rafId = null;
      pending = null;
    },
  };
}

export function renderGuidesIntoContainer(container: HTMLElement | null, guides: AlignmentGuide[]): void {
  if (!container) return;
  while (container.firstChild) container.removeChild(container.firstChild);
  for (const g of guides) {
    const line = document.createElement("div");
    if (g.orientation === "v") {
      line.className = `vr-snap-guide-v is-${g.kind}`;
      line.style.left = `${Math.round(g.pos)}px`;
      line.style.top = `${Math.round(Math.max(0, g.start))}px`;
      line.style.height = `${Math.max(12, Math.round(g.end - g.start))}px`;
    } else {
      line.className = `vr-snap-guide-h is-${g.kind}`;
      line.style.top = `${Math.round(g.pos)}px`;
      line.style.left = `${Math.round(Math.max(0, g.start))}px`;
      line.style.width = `${Math.max(12, Math.round(g.end - g.start))}px`;
    }
    container.appendChild(line);
  }
}
