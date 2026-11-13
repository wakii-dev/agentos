import { describe, expect, it } from "vitest";
import { HEAD_CLEAR_PX, headOnStage } from "./NameplateStage";
import { TAG_SIDE_PX } from "./cameraShots";

const size = { width: 1440, height: 900 };
/** The rail at the left and the timeline at the bottom, in stage px. */
const chrome = [{ l: 12, t: 60, r: 60, b: 790 }, { l: 12, t: 790, r: 1428, b: 888 }];

describe("headOnStage: a tag only for a head the visitor can see (look-2 Request 3)", () => {
  it("is true for a head on the open stage, edges included", () => {
    expect(headOnStage(720, 450, size, chrome)).toBe(true);
    expect(headOnStage(0, 450, size, [])).toBe(true);
    expect(headOnStage(1440, 0, size, [])).toBe(true);
  });
  it("is false past any edge of the stage (the overview's 'Giám đốc Vận hành' at x = -4)", () => {
    expect(headOnStage(-4, 435, size, chrome)).toBe(false);
    expect(headOnStage(1441, 435, size, chrome)).toBe(false);
    expect(headOnStage(700, -1, size, chrome)).toBe(false);
    expect(headOnStage(700, 901, size, chrome)).toBe(false);
    expect(headOnStage(Number.NaN, 400, size, chrome)).toBe(false);
  });
  it("is false under the floating UI: the rail, the timeline", () => {
    expect(headOnStage(30, 400, size, chrome)).toBe(false);
    expect(headOnStage(700, 800, size, chrome)).toBe(false);
  });
  // final-look review: a head just right of the rail (half its figure under it) had its tag pushed along the rail's edge.
  it(`is false within HEAD_CLEAR_PX (${HEAD_CLEAR_PX} px) of the floating UI, true just beyond`, () => {
    expect(headOnStage(61, 400, size, chrome)).toBe(false);
    expect(headOnStage(60 + HEAD_CLEAR_PX, 400, size, chrome)).toBe(false);
    expect(headOnStage(61 + HEAD_CLEAR_PX, 400, size, chrome)).toBe(true);
    expect(headOnStage(700, 790 - HEAD_CLEAR_PX - 1, size, chrome)).toBe(true);
    // The cameras keep a subject's head this far inside the safe area: a framed subject never loses its tag to the margin.
    expect(HEAD_CLEAR_PX).toBeLessThanOrEqual(TAG_SIDE_PX);
  });
});
