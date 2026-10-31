import { afterEach, describe, expect, it } from "vitest";
import { enumLabel, prettifyCode } from "@/lib/enumLabel";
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
