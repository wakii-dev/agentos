import { describe, expect, it } from "vitest";
import {
  MONTH_NAMES, addDays, addMonths, clampIso, dayAriaLabel, endOfWeek, formatDisplay, initialFocus,
  isOutOfRange, isValidIso, maskDisplay, maskDisplayWithCaret, monthGrid, monthLabel, monthYearOf, navigateKey,
  parseDisplay, startOfWeek, todayIso, withMonthYear, yearOptions,
} from "./datePickerModel";
import { t } from "@/lib/i18n";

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
  it("parseDisplay nhận 8 chữ số liền và dấu / - .", () => {
    expect(parseDisplay("18122026")).toBe("2026-12-18");
    expect(parseDisplay(" 18122026 ")).toBe("2026-12-18");
    expect(parseDisplay("18-12-2026")).toBe("2026-12-18");
    expect(parseDisplay("18.12.2026")).toBe("2026-12-18");
    expect(parseDisplay("1-2-2026")).toBe("2026-02-01");
    // Không trộn dấu, không nhận số liền thiếu/thừa chữ số, không nhận ISO.
    expect(parseDisplay("18/12-2026")).toBeNull();
    expect(parseDisplay("1812202")).toBeNull();
    expect(parseDisplay("181220266")).toBeNull();
    expect(parseDisplay("31022026")).toBeNull();
    expect(parseDisplay("2026-12-18")).toBeNull();
  });
});

describe("datePickerModel — maskDisplay (gõ số)", () => {
  it.each([
    ["", ""],
    ["1", "1"],
    ["18", "18"],
    ["181", "18/1"],
    ["1812", "18/12"],
    ["18122", "18/12/2"],
    ["18122026", "18/12/2026"],
    ["181220261234", "18/12/2026"],
    ["18/12/2026", "18/12/2026"],
    ["18-12-2026", "18/12/2026"],
    ["18.12.2026", "18/12/2026"],
  ])("%j → %j", (raw, want) => {
    expect(maskDisplay(raw)).toBe(want);
  });
  it("giữ dấu tách người dùng gõ sau 1 chữ số; bỏ ký tự lạ và dấu thừa", () => {
    expect(maskDisplay("1/2/2026")).toBe("1/2/2026");
    expect(maskDisplay("1/")).toBe("1/");
    expect(maskDisplay("/")).toBe("");
    expect(maskDisplay("1//2")).toBe("1/2");
    expect(maskDisplay("ab1c8")).toBe("18");
    expect(maskDisplay("18/12/2026/")).toBe("18/12/2026");
  });
  it("xoá lùi không bị chèn lại dấu /", () => {
    // Từ "18/1" xoá 1 ký tự ⇒ "18" (không thành "18/"); xoá tiếp ⇒ "1".
    expect(maskDisplay("18")).toBe("18");
    expect(maskDisplay("1")).toBe("1");
    // Xoá dấu "/" giữa chuỗi đầy đủ vẫn dựng lại đúng.
    expect(maskDisplay("1812/2026")).toBe("18/12/2026");
  });
});

describe("datePickerModel — maskDisplayWithCaret", () => {
  it.each([
    ["010", 3, "01/0", 4], // gõ ở cuối: con trỏ theo "/" vừa chèn
    ["198/12", 2, "19/8/12", 2], // gõ giữa chuỗi: con trỏ ngay sau chữ số vừa gõ
    ["1/", 2, "1/", 2], // dấu tách người dùng gõ được giữ
    ["abc", 3, "", 0], // ký tự lạ bị bỏ
    ["01012025", 8, "01/01/2025", 10],
  ])("%j @%i → %j @%i", (raw, caret, text, want) => {
    expect(maskDisplayWithCaret(raw, caret)).toEqual({ text, caret: want });
  });
  it("kẹp con trỏ trong biên chuỗi", () => {
    expect(maskDisplayWithCaret("12", 99).caret).toBe(2);
    expect(maskDisplayWithCaret("12", -5).caret).toBe(0);
  });
  it("gõ liên tục từng phím 01012025 (mỗi lần = chuỗi trước + 1 ký tự) ⇒ 01/01/2025", () => {
    let text = "";
    for (const ch of "01012025") text = maskDisplayWithCaret(text + ch, (text + ch).length).text;
    expect(text).toBe("01/01/2025");
    expect(parseDisplay(text)).toBe("2025-01-01");
  });
});

describe("datePickerModel — tháng/năm", () => {
  it("withMonthYear giữ ngày, kẹp cuối tháng và min/max", () => {
    expect(withMonthYear("2026-10-20", 2025, 10)).toBe("2025-11-20");
    expect(withMonthYear("2026-01-31", 2026, 1)).toBe("2026-02-28");
    expect(withMonthYear("2028-03-31", 2028, 1)).toBe("2028-02-29");
    expect(withMonthYear("2026-10-20", 2026, 3, "2026-06-01")).toBe("2026-06-01");
    expect(withMonthYear("2026-10-20", 2030, 0, undefined, "2027-12-31")).toBe("2027-12-31");
    expect(withMonthYear("bad", 2026, 0)).toBe("bad");
  });
  it("monthYearOf", () => {
    expect(monthYearOf("2026-10-20")).toEqual({ year: 2026, month0: 9 });
    expect(monthYearOf("")).toBeNull();
  });
  it("yearOptions: mặc định −10…+5, theo min/max, luôn chứa năm đang xem", () => {
    const years = yearOptions("2026-10-20", "2026-12-18");
    expect(years[0]).toBe(2016);
    expect(years[years.length - 1]).toBe(2031);
    expect(years).toHaveLength(16);
    expect(yearOptions("2025-06-01", "2026-12-18", "2024-05-01", "2027-01-01")).toEqual([2024, 2025, 2026, 2027]);
    expect(yearOptions("2026-10-20", "2026-12-18", "2024-05-01")[0]).toBe(2024);
    expect(yearOptions("2026-10-20", "2026-12-18", undefined, "2027-01-01").pop()).toBe(2027);
    expect(yearOptions("2040-01-01", "2026-12-18").pop()).toBe(2040);
    expect(yearOptions("2000-01-01", "2026-12-18")[0]).toBe(2000);
  });
  it("MONTH_NAMES đủ 12 tháng", () => {
    expect(MONTH_NAMES).toHaveLength(12);
    expect(t(MONTH_NAMES[0])).toBe("Tháng 1");
    expect(t(MONTH_NAMES[11])).toBe("Tháng 12");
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
