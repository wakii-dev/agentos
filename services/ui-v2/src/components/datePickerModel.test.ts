import { describe, expect, it } from "vitest";
import {
  addDays, addMonths, clampIso, dayAriaLabel, endOfWeek, formatDisplay, initialFocus,
  isOutOfRange, isValidIso, monthGrid, monthLabel, navigateKey, parseDisplay, startOfWeek,
  todayIso,
} from "./datePickerModel";

describe("datePickerModel — parse/format", () => {
  it("ISO ↔ dd/MM/yyyy", () => {
    expect(formatDisplay("2026-10-20")).toBe("20/10/2026");
    expect(parseDisplay("20/10/2026")).toBe("2026-10-20");
    expect(parseDisplay(" 1/2/2026 ")).toBe("2026-02-01");
  });
  it("từ chối ngày không có thật / sai định dạng", () => {
    expect(parseDisplay("31/02/2026")).toBeNull();
    expect(parseDisplay("29/02/2026")).toBeNull();
    expect(parseDisplay("29/02/2028")).toBe("2028-02-29");
    expect(parseDisplay("2026-10-20")).toBeNull();
    expect(parseDisplay("20/13/2026")).toBeNull();
    expect(formatDisplay("")).toBe("");
    expect(formatDisplay("2026-02-30")).toBe("");
    expect(isValidIso("2026-10-20")).toBe(true);
    expect(isValidIso("20/10/2026")).toBe(false);
  });
  it("todayIso theo giờ máy", () => {
    expect(todayIso(new Date(2026, 9, 29, 23, 59))).toBe("2026-10-29");
  });
});

describe("datePickerModel — số học ngày", () => {
  it("addDays qua tháng/năm", () => {
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
    expect(addDays("2026-03-01", -1)).toBe("2026-02-28");
  });
  it("addMonths kẹp cuối tháng", () => {
    expect(addMonths("2026-01-31", 1)).toBe("2026-02-28");
    expect(addMonths("2026-01-15", -1)).toBe("2025-12-15");
    expect(addMonths("2026-11-30", 2)).toBe("2027-01-30");
  });
  it("tuần bắt đầu Thứ 2", () => {
    // 2026-10-20 là Thứ ba.
    expect(startOfWeek("2026-10-20")).toBe("2026-10-19");
    expect(endOfWeek("2026-10-20")).toBe("2026-10-25");
    expect(startOfWeek("2026-10-25")).toBe("2026-10-19"); // Chủ nhật thuộc tuần trước
  });
  it("min/max", () => {
    expect(isOutOfRange("2026-10-01", "2026-10-05")).toBe(true);
    expect(isOutOfRange("2026-10-31", undefined, "2026-10-30")).toBe(true);
    expect(isOutOfRange("2026-10-10", "2026-10-05", "2026-10-30")).toBe(false);
    expect(clampIso("2026-10-01", "2026-10-05")).toBe("2026-10-05");
    expect(clampIso("2026-11-01", undefined, "2026-10-30")).toBe("2026-10-30");
  });
});

describe("datePickerModel — lưới & nhãn", () => {
  it("lưới 6×7, ô đầu là Thứ 2", () => {
    const g = monthGrid("2026-10-20");
    expect(g).toHaveLength(6);
    g.forEach((w) => expect(w).toHaveLength(7));
    // 01/10/2026 là Thứ năm ⇒ ô đầu 28/09 (Thứ 2).
    expect(g[0][0]).toEqual({ iso: "2026-09-28", day: 28, inMonth: false });
    expect(g[0][3]).toEqual({ iso: "2026-10-01", day: 1, inMonth: true });
    expect(g.flat().filter((c) => c.inMonth)).toHaveLength(31);
  });
  it("nhãn tiếng Việt", () => {
    expect(monthLabel("2026-10-20")).toBe("Tháng 10 năm 2026");
    expect(dayAriaLabel("2026-10-20")).toBe("Thứ ba, 20/10/2026");
    expect(dayAriaLabel("2026-10-25")).toBe("Chủ nhật, 25/10/2026");
  });
});

describe("datePickerModel — điều hướng bàn phím", () => {
  const d = "2026-10-20";
  it.each([
    ["ArrowLeft", "2026-10-19"], ["ArrowRight", "2026-10-21"],
    ["ArrowUp", "2026-10-13"], ["ArrowDown", "2026-10-27"],
    ["PageUp", "2026-09-20"], ["PageDown", "2026-11-20"],
    ["Home", "2026-10-19"], ["End", "2026-10-25"],
  ])("%s → %s", (key, want) => {
    expect(navigateKey(key, d)).toBe(want);
  });
  it("phím lạ ⇒ null; kẹp min/max", () => {
    expect(navigateKey("a", d)).toBeNull();
    expect(navigateKey("ArrowLeft", d, "2026-10-20")).toBe("2026-10-20");
    expect(navigateKey("PageDown", d, undefined, "2026-10-31")).toBe("2026-10-31");
  });
  it("initialFocus: value hợp lệ, không thì hôm nay, kẹp min/max", () => {
    expect(initialFocus("2026-10-20", "2026-01-01")).toBe("2026-10-20");
    expect(initialFocus("", "2026-01-01")).toBe("2026-01-01");
    expect(initialFocus("", "2026-01-01", "2026-03-01")).toBe("2026-03-01");
  });
});
