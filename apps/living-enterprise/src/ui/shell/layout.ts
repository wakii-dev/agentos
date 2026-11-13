/**
 * Geometry of the floating chrome over the full-bleed stage (px) — one source, so the panel, the
 * drawer, the KPI strip and the HUD placement cannot disagree about where the chrome is.
 *
 *   ┌ header ──────────────────────────────────────── controls ┐  MARGIN … TOP_INSET
 *   │ KPI strip                                    [toggle]┌────┤  TOP_INSET … TOP_BAND_BOTTOM
 *   │ legend + team chips (Living Office)                  │ panel   PODS_BAND_H
 *   │ rail                  3D stage (whole viewport)      │
 *   │                                                      └────┤  … BOTTOM_INSET
 *   └ timeline ─────────────────────────────────────────────────┘
 */
export const MARGIN = 12;
export const HEADER_H = 40;
/** Where floating content starts below the header. */
export const TOP_INSET = MARGIN + HEADER_H + 8;
export const KPI_H = 52;
/** First free row on the stage below the KPI strip. */
export const TOP_BAND_BOTTOM = TOP_INSET + KPI_H;
/**
 * The legend and the team chips under the KPI strip: a legend pill (28) + a gap (4) + a chip strip (32).
 * Fixed, because the chips scroll instead of wrapping. Everything that floats below the KPI strip
 * starts under this band, so it never has to ask whether the strip is there.
 */
export const PODS_BAND_H = 64;
export const RAIL_W = 48;
/** Where the stage starts, right of the rail: what floats on it centres between here and the panel (`rightInset`). */
export const STAGE_LEFT = MARGIN + RAIL_W + MARGIN;
/** Transport + scrubber, step chips, and the latest-activity line. */
export const TIMELINE_H = 96;
/** Floating content stops here, above the timeline. */
export const BOTTOM_INSET = MARGIN + TIMELINE_H + 10;
export const PANEL_W = 400;
export const DRAWER_W = 440;
/** The walk controls' row at the bottom centre (src/ui/walk, mounted in `walk-dock`). */
export const WALK_DOCK_H = 48;

/** Where the walk dock sits: on the timeline when it shows, else near the bottom edge. */
export function walkDockBottom(timeline: boolean): number {
  return timeline ? BOTTOM_INSET : MARGIN;
}

/** Where the command pill sits: just above the walk dock. */
export function commandDockBottom(timeline: boolean): number {
  return timeline ? BOTTOM_INSET + 6 : walkDockBottom(false) + WALK_DOCK_H + 6;
}
