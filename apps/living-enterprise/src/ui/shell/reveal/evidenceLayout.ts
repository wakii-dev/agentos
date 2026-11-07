/**
 * How the evidence cards are laid out: every card on screen when they fit, paging only when they do
 * not. One row when the cards fit the width at their minimum size; two rows (as many columns as half
 * the cards) when the stage is tall enough and those columns still meet the minimum width; otherwise
 * one row that pages sideways by whole cards. Pure, so the rule is unit-tested; the strip measures.
 */
import { columnsFor, widthFor } from "../useColumns";

/** A stage at least this tall (px) has room for two rows of cards under the headline (the headline's own breakpoint). */
export const TALL_STAGE_PX = 800;

export interface EvidenceLayout {
  rows: 1 | 2;
  columns: number;
  width: number;
  /** More cards than the layout shows: the row scrolls by whole cards, with ‹ ›. */
  paged: boolean;
}

export function evidenceLayout(cards: number, available: number, minWidth: number, gap: number, maxRows: 1 | 2): EvidenceLayout {
  const fit = columnsFor(available, minWidth, gap);
  if (cards <= fit.count) return { rows: 1, columns: fit.count, width: fit.width, paged: false };
  if (maxRows === 2) {
    const columns = Math.ceil(cards / 2);
    if (columns <= fit.count) return { rows: 2, columns, width: widthFor(available, columns, gap), paged: false };
  }
  return { rows: 1, columns: fit.count, width: fit.width, paged: true };
}
