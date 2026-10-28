import { describe, expect, it } from "vitest";
import { ApiError } from "@/lib/http";
import {
  docWriteError, isCutoverDeferred, kbDocumentSearch, todayLocal, validateDocDates,
} from "@/components/kb/DocLifecycleShared";

describe("BR-07 — luật ngày phía FE", () => {
  const today = "2026-10-27";
  it("hiệu lực ở quá khứ được nhận", () => {
    expect(validateDocDates("2020-01-01", "", today)).toBeNull();
  });
  it("hết hiệu lực ≤ hôm nay bị chặn", () => {
    expect(validateDocDates("", "2026-10-27", today)).toBe("Ngày hết hiệu lực phải sau hôm nay.");
  });
  it("hết hiệu lực ≤ hiệu lực bị chặn", () => {
    expect(validateDocDates("2027-01-01", "2027-01-01", today)).toBe("Ngày hết hiệu lực phải sau ngày hiệu lực.");
  });
  it("không đổi ngày hết hiệu lực ⇒ không kiểm lại (server chỉ kiểm ngày đã đổi)", () => {
    expect(validateDocDates("", "2020-01-01", today, false)).toBeNull();
  });
  it("todayLocal dạng YYYY-MM-DD theo giờ địa phương", () => {
    expect(todayLocal(new Date(2026, 0, 5))).toBe("2026-01-05");
  });
});

describe("lỗi ghi + liên kết", () => {
  it("STALE_VERSION ⇒ stale + câu server", () => {
    const err = new ApiError(409, "Conflict", JSON.stringify({
      detail: { error: "STALE_VERSION", message_vi: "Đã được A xử lý lúc T." },
    }));
    expect(docWriteError(err, "x")).toEqual({ message: "Đã được A xử lý lúc T.", stale: true });
  });
  it("lỗi không đọc được ⇒ fallback", () => {
    expect(docWriteError(new Error("boom"), "fallback")).toEqual({ message: "fallback", stale: false });
  });
  it("kbDocumentSearch", () => {
    expect(kbDocumentSearch(12)).toBe("?tab=documents&doc=12");
  });
  it("cutover hoãn = đã xác nhận, chưa tra cứu, còn mở", () => {
    const base = { supersedes_id: 3, replace_confirmed: true, serving: false, lifecycle_status: "effective" } as never;
    expect(isCutoverDeferred(base)).toBe(true);
    expect(isCutoverDeferred({ ...(base as object), serving: true } as never)).toBe(false);
  });
});
