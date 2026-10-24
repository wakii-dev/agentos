/** Mã 409 của `POST /devices/test-replays` ⇒ câu tiếng Việt nói lý do + việc cần cấp, không in mã thô. */
import { describe, expect, it } from "vitest";
import { ApiError } from "@/lib/http";
import { testReplayCreateErrorMessage } from "@/lib/deviceTestReplayApi";

const conflict = (detail: unknown) => new ApiError(409, "Conflict", JSON.stringify({ detail }));

describe("testReplayCreateErrorMessage", () => {
  it("download_write_capability_missing ⇒ nói thiếu file.write và cần thư mục “Đọc và ghi”", () => {
    const text = testReplayCreateErrorMessage(conflict("download_write_capability_missing"), "x");
    expect(text).toContain("file.write");
    expect(text).toContain("Ghi tệp trong thư mục được cấp");
    expect(text).toContain("Đọc và ghi");
    expect(text).not.toContain("download_write_capability_missing");
  });

  it("download_grant_missing và device_unavailable có câu riêng, không phải mã", () => {
    for (const code of ["download_grant_missing", "device_unavailable"]) {
      const text = testReplayCreateErrorMessage(conflict(code), "x");
      expect(text).not.toContain(code);
      expect(text).toContain("Thiết bị");
    }
  });

  it("mã lạ / lỗi khác ⇒ bộ định dạng chung (chữ server, hoặc fallback)", () => {
    expect(testReplayCreateErrorMessage(conflict("Đã có lần chạy thử."), "x")).toBe("Đã có lần chạy thử.");
    expect(testReplayCreateErrorMessage(conflict("toString"), "x")).toBe("toString");
    expect(testReplayCreateErrorMessage(new TypeError("Failed to fetch"), "Mất kết nối.")).toBe("Mất kết nối.");
  });
});
