import { describe, expect, it } from "vitest";
import { evidenceLayout } from "./evidenceLayout";

// The reveal's inner width at 1440 (1120 card − 48 padding) and at 1280 (free stage − 48).
const W1440 = 1072;
const W1280 = 1280 - 72 - 12 - 48;

describe("evidenceLayout", () => {
  it("shows six cards whole on a tall stage: two rows of three, no paging", () => {
    expect(evidenceLayout(6, W1440, 224, 8, 2)).toEqual({ rows: 2, columns: 3, width: 352, paged: false });
    // Eight cards: four columns of two rows still meet the minimum width.
    expect(evidenceLayout(8, W1440, 224, 8, 2)).toEqual({ rows: 2, columns: 4, width: 262, paged: false });
  });
  it("pages one row by whole cards when the stage is short", () => {
    expect(evidenceLayout(6, W1280, 224, 8, 1)).toEqual({ rows: 1, columns: 4, width: 281, paged: true });
    expect(evidenceLayout(6, W1440, 224, 8, 1)).toEqual({ rows: 1, columns: 4, width: 262, paged: true });
  });
  it("pages when two rows would squeeze the cards under their minimum width", () => {
    // Ten cards → five columns of 208 px < 224: back to one paged row of four.
    expect(evidenceLayout(10, W1440, 224, 8, 2)).toEqual({ rows: 1, columns: 4, width: 262, paged: true });
  });
  it("keeps one unpaged row when every card already fits", () => {
    expect(evidenceLayout(3, W1440, 224, 8, 2)).toEqual({ rows: 1, columns: 4, width: 262, paged: false });
    // Unmeasured (jsdom): one minimum-width column, paging for anything more than one card.
    expect(evidenceLayout(6, 0, 224, 8, 2)).toEqual({ rows: 1, columns: 1, width: 224, paged: true });
  });
});
