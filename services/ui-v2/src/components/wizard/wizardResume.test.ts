/**
 * `wizardResume` giờ chỉ còn phần KHÔNG phải state.
 *
 * Việc suy "bước đang dở" đã chuyển vào state container duy nhất (R-5 · INV-1 §3.4);
 * các test của nó nằm cùng luật đó ở `components/teach/teachReducer.test.ts`
 * ("biểu mẫu dự phòng là cùng một SoT"), không nhân bản ở đây.
 */
import { describe, expect, it } from "vitest";
import { sampleSlotSelection } from "@/components/wizard/wizardResume";

describe("portal v2 wizard resume", () => {
  it("restores input and expected slots from persisted intake samples", () => {
    expect(sampleSlotSelection({
      data: { sample_columns: { upload_1: {}, portal_sales: {}, expected: {} } },
    })).toEqual({
      inputSlots: ["upload_1", "portal_sales"],
      expectedSlot: "expected",
    });
  });
});
