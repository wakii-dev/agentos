import { describe, expect, it } from "vitest";

import { fieldDisplayValue } from "./deviceWriteApi";

describe("fieldDisplayValue (review Pass 2 — same rule as Cowork writeConfirm.ts)", () => {
  it("a withheld (null) value is masked, never shown as empty", () => {
    const masked = fieldDisplayValue({ seq: 1, label: "a", value: null, sensitive: true });
    expect(fieldDisplayValue({ seq: 1, label: "a", value: null, sensitive: false })).toBe(masked);
    expect(fieldDisplayValue({ seq: 1, label: "a", value: "", sensitive: false })).toBe("(để trống)");
    expect(fieldDisplayValue({ seq: 1, label: "a", value: "x", sensitive: false })).toBe("x");
  });
});
