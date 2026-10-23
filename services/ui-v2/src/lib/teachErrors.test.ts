/** TD-0414: `formatApiError` — bộ định dạng lỗi DÙNG CHUNG; không bao giờ trả chữ lỗi thô. */
import { describe, expect, it } from "vitest";
import { ApiError } from "@/lib/http";
import { formatApiError, teachErrorMessage } from "@/lib/teachErrors";

describe("formatApiError", () => {
  it("lỗi không phải ApiError (mạng/JS) ⇒ câu fallback, không phải `message`", () => {
    expect(formatApiError(new TypeError("Failed to fetch"), "Mất kết nối.")).toBe("Mất kết nối.");
    expect(formatApiError("boom", "Mất kết nối.")).toBe("Mất kết nối.");
  });

  it("ApiError không có thân canonical ⇒ fallback, không phải `status statusText`", () => {
    expect(formatApiError(new ApiError(500, "Server Error", ""), "Thử lại sau.")).toBe("Thử lại sau.");
  });

  it("thân canonical ⇒ chữ backend soạn", () => {
    const err = new ApiError(409, "Conflict", JSON.stringify({ detail: { detail: "Đang đồng bộ." } }));
    expect(formatApiError(err, "x")).toBe("Đang đồng bộ.");
  });

  it("429 có câu tiếng Việt của backend (hạn mức bài dạy) ⇒ chính câu đó; 429 khác ⇒ câu chung", () => {
    const budget = new ApiError(429, "Too Many Requests", JSON.stringify({ detail: {
      error: "LESSON_TOKEN_BUDGET_EXCEEDED", message_vi: "Bài dạy này đã dùng hết hạn mức 10.000 token.",
      detail: "Bài dạy này đã dùng hết hạn mức 10.000 token." } }));
    expect(formatApiError(budget, "x")).toBe("Bài dạy này đã dùng hết hạn mức 10.000 token.");
    const plain = new ApiError(429, "Too Many Requests", JSON.stringify({ detail: {
      error: "RATE_LIMITED", detail: "chat limit exceeded (30/session/hr)" } }));
    expect(formatApiError(plain, "x")).toBe("Bạn vừa gửi quá nhiều yêu cầu — chờ một chút rồi thử lại.");
  });

  it("teachErrorMessage là CÙNG một hàm (không phải bộ định dạng thứ hai)", () => {
    expect(teachErrorMessage).toBe(formatApiError);
  });
});
