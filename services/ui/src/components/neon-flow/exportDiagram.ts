import { toPng, toSvg } from 'html-to-image';
import { getNodesBounds, getViewportForBounds, type Node } from '@xyflow/react';

/**
 * Export the WHOLE orchestration graph (regardless of current pan/zoom) to a
 * PNG or SVG file, themed with the app's `--paper` background.
 *
 * Recipe (per React Flow's official download-image guide, pinned to
 * html-to-image@1.11.11 — newer versions are broken for image export):
 *   getNodesBounds(nodes) → getViewportForBounds(bounds, w, h, minZoom, maxZoom,
 *   padding) → toPng/toSvg(.react-flow__viewport, { width, height, style:
 *   { width, height, transform } }).
 *
 * CSS custom properties do NOT auto-resolve inside the html-to-image clone, so
 * we resolve `--paper` to a concrete value and pass it as backgroundColor.
 *
 * IMPORTANT — virtualization: this clones the LIVE `.react-flow__viewport` DOM, so
 * it can only capture nodes currently MOUNTED. React Flow virtualizes large graphs
 * (`onlyRenderVisibleElements`) and only mounts the visible region, which would
 * silently drop off-viewport nodes from the image. The caller MUST therefore mount
 * every node before invoking this (e.g. force `onlyRenderVisibleElements=false` +
 * fitView the full graph + await a paint). NeonOrchestrationDiagram.onExport does
 * exactly that for graphs above the virtualization threshold.
 */

/** Max rendered edge of an exported image — keeps very large graphs sane. */
const MAX_IMAGE_PX = 4096;
const MIN_ZOOM = 0.2;
const MAX_ZOOM = 2;
const PADDING = 0.1;

function resolvePaper(): string {
  if (typeof document === 'undefined') return 'white';
  const v = getComputedStyle(document.documentElement).getPropertyValue('--paper').trim();
  return v || 'white';
}

function triggerDownload(dataUrl: string, filename: string): void {
  const a = document.createElement('a');
  a.setAttribute('download', filename);
  a.setAttribute('href', dataUrl);
  a.click();
}

export interface ExportResult {
  width: number;
  height: number;
  backgroundColor: string;
}

/**
 * Compute the export viewport for the full node set and run the requested
 * exporter. Returns the dimensions/background used (handy for tests). Resolves
 * to null and no-ops when there are no nodes or the viewport element is absent.
 */
export async function exportDiagram(
  format: 'png' | 'svg',
  nodes: Node[],
): Promise<ExportResult | null> {
  if (!nodes || nodes.length === 0) return null;
  const viewportEl = document.querySelector<HTMLElement>('.react-flow__viewport');
  if (!viewportEl) return null;

  const bounds = getNodesBounds(nodes);
  // Target image size = node bounds; clamp each edge to MAX_IMAGE_PX so a huge
  // graph cannot blow up memory. Guard against zero (jsdom / empty measure).
  const rawW = Math.max(1, Math.ceil(bounds.width));
  const rawH = Math.max(1, Math.ceil(bounds.height));
  const scale = Math.min(1, MAX_IMAGE_PX / rawW, MAX_IMAGE_PX / rawH);
  const imageWidth = Math.max(1, Math.round(rawW * scale));
  const imageHeight = Math.max(1, Math.round(rawH * scale));

  const viewport = getViewportForBounds(
    bounds,
    imageWidth,
    imageHeight,
    MIN_ZOOM,
    MAX_ZOOM,
    PADDING,
  );

  const backgroundColor = resolvePaper();
  const options = {
    backgroundColor,
    width: imageWidth,
    height: imageHeight,
    style: {
      width: `${imageWidth}px`,
      height: `${imageHeight}px`,
      transform: `translate(${viewport.x}px, ${viewport.y}px) scale(${viewport.zoom})`,
    },
  };

  if (format === 'png') {
    const dataUrl = await toPng(viewportEl, options);
    triggerDownload(dataUrl, 'orchestration.png');
  } else {
    const dataUrl = await toSvg(viewportEl, options);
    triggerDownload(dataUrl, 'orchestration.svg');
  }

  return { width: imageWidth, height: imageHeight, backgroundColor };
}
