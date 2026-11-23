import { afterEach, describe, expect, it } from "vitest";
import { fmtConversationTime } from "@/lib/format";
import { setLocale } from "@/lib/i18n";

describe("fmtConversationTime", () => {
  afterEach(async () => { await setLocale("vi"); });
  it("giờ local, dd/mm/yyyy · hh:mm, 24 giờ, đệm số 0", () => {
    expect(fmtConversationTime(new Date(2026, 10, 19, 14, 5).toISOString())).toBe("19/11/2026 · 14:05");
    expect(fmtConversationTime(new Date(2026, 0, 3, 0, 7).toISOString())).toBe("03/01/2026 · 00:07");
    expect(fmtConversationTime(new Date(2026, 5, 9, 23, 59).toISOString())).toBe("09/06/2026 · 23:59");
  });
  it("vi = en", async () => {
    const iso = new Date(2026, 10, 19, 14, 5).toISOString();
    await setLocale("en");
    expect(fmtConversationTime(iso)).toBe("19/11/2026 · 14:05");
  });
  it.each([null, undefined, "", "không phải ngày"])("rỗng/không hợp lệ (%j) ⇒ —", (v) => {
    expect(fmtConversationTime(v)).toBe("—");
  });
});
