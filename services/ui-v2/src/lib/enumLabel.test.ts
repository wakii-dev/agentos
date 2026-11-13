import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { enumLabel, enumTitle, prettifyCode, resetUnknownEnumCounts, unknownEnumCounts } from "@/lib/enumLabel";
import { defineMessages, setLocale } from "@/lib/i18n";

const MSG = defineMessages({
  known: { id: "nav.overview", defaultMessage: "Giới thiệu chung", description: "test" },
});
const TABLE = { known: MSG.known };

afterEach(async () => { await setLocale("vi"); });

describe("enumLabel — giá trị enum lạ từ máy chủ không bao giờ ném lỗi (#1682)", () => {
  it("giá trị có trong bảng ⇒ nhãn dịch theo ngôn ngữ", async () => {
    expect(enumLabel(TABLE, "known")).toBe("Giới thiệu chung");
    await setLocale("en");
    expect(enumLabel(TABLE, "known")).toBe("Overview");
  });

  it("giá trị ngoài bảng ⇒ mã đã làm đẹp, không ném", () => {
    expect(() => enumLabel(TABLE, "runner_pat")).not.toThrow();
    expect(enumLabel(TABLE, "runner_pat")).toBe("Runner pat");
    expect(enumLabel(TABLE, "some-new.value")).toBe("Some new value");
  });

  it("khoá kế thừa từ Object.prototype (toString, __proto__, constructor) không bị coi là nhãn", () => {
    for (const v of ["toString", "constructor", "__proto__", "hasOwnProperty"]) {
      expect(() => enumLabel(TABLE, v)).not.toThrow();
    }
  });

  it("null / undefined / rỗng ⇒ dấu gạch; chuỗi đã là chữ người đọc giữ nguyên", () => {
    expect(enumLabel(TABLE, null)).toBe("—");
    expect(enumLabel(TABLE, undefined)).toBe("—");
    expect(enumLabel(TABLE, "")).toBe("—");
    expect(prettifyCode("Đang chờ duyệt")).toBe("Đang chờ duyệt");
  });
});

describe("enumLabel — giá trị lạ không im lặng (#1685)", () => {
  let warn: ReturnType<typeof vi.spyOn>;
  beforeEach(() => {
    resetUnknownEnumCounts();
    warn = vi.spyOn(console, "warn").mockImplementation(() => {});
  });
  afterEach(() => warn.mockRestore());

  it("giá trị lạ: cảnh báo MỘT lần mỗi giá trị, đếm số lần gặp, vẫn trả mã làm đẹp", () => {
    for (let i = 0; i < 3; i++) expect(enumLabel(TABLE, "runner_pat")).toBe("Runner pat");
    enumLabel(TABLE, "approver_pat");
    expect(warn).toHaveBeenCalledTimes(2);
    expect(String(warn.mock.calls[0]![0])).toContain("runner_pat");
    expect(Object.values(unknownEnumCounts()).sort()).toEqual([1, 3]);
  });

  it("giá trị có trong bảng, rỗng hay null: không cảnh báo", () => {
    enumLabel(TABLE, "known");
    enumLabel(TABLE, null);
    enumLabel(TABLE, "");
    expect(warn).not.toHaveBeenCalled();
    expect(unknownEnumCounts()).toEqual({});
  });

  it("cùng giá trị lạ ở hai bảng khác nhau được báo riêng", () => {
    enumLabel(TABLE, "x_new");
    enumLabel({ known: MSG.known }, "x_new");
    expect(warn).toHaveBeenCalledTimes(2);
  });

  it("số cảnh báo bị chặn trên: dữ liệu rác không làm phình bộ nhớ", () => {
    for (let i = 0; i < 500; i++) enumLabel(TABLE, `junk_${i}`, "TABLE");
    // 200 cảnh báo giá trị + đúng MỘT cảnh báo chạm trần (#1715).
    expect(warn.mock.calls.length).toBe(201);
    expect(Object.keys(unknownEnumCounts()).length).toBeLessThanOrEqual(200);
  });

  it("chạm trần: cảnh báo riêng đúng một lần, nêu bảng; trước trần không có cảnh báo trần (#1715)", () => {
    for (let i = 0; i < 200; i++) enumLabel(TABLE, `v_${i}`, "TABLE");
    expect(warn).toHaveBeenCalledTimes(200);
    expect(warn.mock.calls.some((c) => /already reported/.test(String(c[0])))).toBe(false);
    enumLabel(TABLE, "over_1", "TABLE");
    enumLabel(TABLE, "over_2", "TABLE");
    enumLabel(TABLE, "over_3", "TABLE");
    expect(warn).toHaveBeenCalledTimes(201);
    const last = String(warn.mock.calls[200]![0]);
    expect(last).toContain("200 distinct unknown enum values already reported");
    expect(last).toContain('"TABLE"');
    // reset (test) cho báo lại từ đầu
    resetUnknownEnumCounts();
    for (let i = 0; i < 201; i++) enumLabel(TABLE, `w_${i}`, "TABLE");
    expect(warn.mock.calls.filter((c) => /already reported/.test(String(c[0])))).toHaveLength(2);
  });

  it("cảnh báo nêu TÊN bảng nhãn; không truyền tên ⇒ nêu id bảng (tương thích) (#1715)", () => {
    enumLabel(TABLE, "x_named", "WORKFLOW_STATUS");
    expect(String(warn.mock.calls[0]![0])).toContain('label table "WORKFLOW_STATUS"');
    enumLabel({ known: MSG.known }, "x_anon");
    expect(String(warn.mock.calls[1]![0])).toMatch(/label table #\d+ \(unnamed\)/);
    // tên không đổi kết quả hiển thị
    expect(enumLabel(TABLE, "x_named", "WORKFLOW_STATUS")).toBe(enumLabel(TABLE, "x_named"));
  });

  it("enumTitle trả mã gốc để gắn title; rỗng ⇒ undefined", () => {
    expect(enumTitle("runner_pat")).toBe("runner_pat");
    expect(enumTitle("known")).toBe("known");
    expect(enumTitle(null)).toBeUndefined();
    expect(enumTitle("")).toBeUndefined();
  });
});
