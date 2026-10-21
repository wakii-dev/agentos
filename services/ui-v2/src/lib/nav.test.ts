import { describe, expect, it } from "vitest";
import { NAV_ITEMS, TEACH_PATH, navLabel } from "@/lib/nav";

describe("navLabel (TD-0530)", () => {
  it("đọc nhãn từ NAV_ITEMS — tab Dạy việc", () => {
    expect(navLabel(TEACH_PATH)).toBe("Dạy việc");
    expect(NAV_ITEMS.some((i) => i.to === TEACH_PATH)).toBe(true);
  });

  it("route không có trong nav ⇒ ném lỗi, không trả chuỗi rỗng", () => {
    expect(() => navLabel("/no-such-tab")).toThrow(/no-such-tab/);
  });
});
