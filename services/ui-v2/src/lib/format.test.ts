import { afterEach, describe, expect, it } from "vitest";
import { fmtDate, fmtDateTime, fmtNumber, intlLocale, csvCell } from "@/lib/format";
import { setLocale } from "@/lib/i18n";

// spec ui-i18n-en R-3: ngày giờ và số đi theo ngôn ngữ đang chọn (trước đây cố định vi-VN).
afterEach(async () => {
  await setLocale("vi");
});

describe("format theo locale", () => {
  it("vi ⇒ vi-VN: dấu chấm hàng nghìn, phẩy thập phân, ngày dd/MM/yyyy", () => {
    expect(intlLocale()).toBe("vi-VN");
    expect(fmtNumber(1234.5)).toBe("1.234,5");
    expect(fmtDateTime("2026-10-31T09:05:00")).toMatch(/31\/10\/2026/);
  });

  it("en ⇒ en-GB: phẩy hàng nghìn, chấm thập phân, ngày vẫn dd/MM/yyyy (OQ-4)", async () => {
    await setLocale("en");
    expect(intlLocale()).toBe("en-GB");
    expect(fmtNumber(1234.5)).toBe("1,234.5");
    const text = fmtDateTime("2026-10-31T09:05:00");
    expect(text).toMatch(/31\/10\/2026/);
    expect(text).toMatch(/09:05/);
  });

  it("fmtNumber nhận options và trả — khi không phải số", async () => {
    expect(fmtNumber(12.345, { maximumFractionDigits: 1 })).toBe("12,3");
    await setLocale("en");
    expect(fmtNumber(12.345, { maximumFractionDigits: 1 })).toBe("12.3");
    expect(fmtNumber(null)).toBe("—");
    expect(fmtNumber(Number.NaN)).toBe("—");
  });

  it("ISO hỏng hoặc rỗng vẫn trả — ở cả hai ngôn ngữ", async () => {
    expect(fmtDateTime("không phải ngày")).toBe("—");
    await setLocale("en");
    expect(fmtDateTime(null)).toBe("—");
  });
});

describe("fmtDate — ngày không giờ theo ngôn ngữ (#1706)", () => {
  it("YYYY-MM-DD ⇒ dd/MM/yyyy ở vi và en, không lệch ngày theo múi giờ", async () => {
    expect(fmtDate("2026-10-26")).toBe("26/10/2026");
    expect(fmtDate("2026-11-01")).toBe("01/11/2026");
    await setLocale("en");
    expect(fmtDate("2026-10-26")).toBe("26/10/2026");
  });

  it("nhãn không phải ngày đầy đủ (tháng/tuần/chữ) giữ nguyên; rỗng ⇒ —", () => {
    expect(fmtDate("2026-10")).toBe("2026-10");
    expect(fmtDate("2026-W43")).toBe("2026-W43");
    expect(fmtDate("Tuần này")).toBe("Tuần này");
    expect(fmtDate(null)).toBe("—");
    expect(fmtDate("")).toBe("—");
  });
});

describe("csvCell — chống formula injection (rules G8, #1782)", () => {
  // [đầu vào, đầu ra mong đợi]
  const cases: Array<[string, string]> = [
    ["=1+1", "'=1+1"],
    ["+1", "'+1"],
    ["-1", "'-1"],
    ["@SUM(A1)", "'@SUM(A1)"],
    ["\tcmd", "'\tcmd"],            // TAB đầu ô
    ["\r=1+1", "\"'\r=1+1\""],     // CR đầu ô: tiền tố + quote (CR tách dòng)
    ["abc", "abc"],
    ["", ""],
    ["a,b", "\"a,b\""],
    ["nói \"hi\"", "\"nói \"\"hi\"\"\""],
    ["dòng1\ndòng2", "\"dòng1\ndòng2\""],
    ["a\rb", "\"a\rb\""],         // CR giữa ô cũng phải quote
    ["=a,\"b\"", "\"'=a,\"\"b\"\"\""],
    ["a=b", "a=b"],                // chỉ ký tự ĐẦU ô mới là công thức
    ["a\tb", "a\tb"],
  ];
  it.each(cases)("%j ⇒ %j", (input, expected) => {
    expect(csvCell(input)).toBe(expected);
  });

  it("null/undefined ⇒ ô rỗng", () => {
    expect(csvCell(undefined as unknown as string)).toBe("");
    expect(csvCell(null as unknown as string)).toBe("");
  });

  it("không ô nào sau khi escape còn bắt đầu bằng ký tự kích hoạt công thức (kể cả sau dấu quote)", () => {
    for (const lead of ["=", "+", "-", "@", "\t", "\r"]) {
      const out = csvCell(`${lead}payload`);
      expect(out.replace(/^"/, "").startsWith("'"), JSON.stringify(lead)).toBe(true);
    }
  });
});

