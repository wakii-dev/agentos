import { describe, expect, it } from "vitest";
import { ApiError } from "@/lib/http";
import { friendlyStreamError } from "@/components/kb/useKbChat";

/**
 * Quota (R-8): POST /kb/chat is rate-limited; on exceed the BE returns HTTP 429 with
 * a neutral VN body `{detail:{error,scope,retry_after,message_vi}}`. The FE must show
 * `message_vi` (not the raw "429 Too Many Requests") — mirrors rate_limit_redis.
 */
describe("friendlyStreamError (quota 429 → message_vi)", () => {
  const body = (extra: Record<string, unknown>) =>
    JSON.stringify({ detail: { error: "RATE_LIMITED", scope: "user", ...extra } });

  it("surfaces detail.message_vi with the Retry-After hint", () => {
    const err = new ApiError(429, "Too Many Requests", body({ retry_after: 42, message_vi: "Bạn hỏi hơi nhanh rồi." }));
    expect(friendlyStreamError(err)).toBe("Bạn hỏi hơi nhanh rồi. (thử lại sau 42s)");
  });

  it("surfaces detail.message_vi alone when there is no retry_after", () => {
    const err = new ApiError(429, "Too Many Requests", body({ message_vi: "Chậm lại chút nhé." }));
    expect(friendlyStreamError(err)).toBe("Chậm lại chút nhé.");
  });

  it("falls back to a generic VN message when the 429 body is not JSON", () => {
    const err = new ApiError(429, "Too Many Requests", "429 Too Many Requests");
    expect(friendlyStreamError(err)).toBe("Bạn gửi hơi nhanh — vui lòng chờ một chút rồi thử lại.");
  });

  it("falls back when the 429 body has no message_vi", () => {
    const err = new ApiError(429, "Too Many Requests", JSON.stringify({ detail: { error: "RATE_LIMITED" } }));
    expect(friendlyStreamError(err)).toBe("Bạn gửi hơi nhanh — vui lòng chờ một chút rồi thử lại.");
  });

  it("never shows the raw '429' statusText to the user", () => {
    const err = new ApiError(429, "Too Many Requests", body({ retry_after: 5, message_vi: "Đợi tí nha." }));
    expect(friendlyStreamError(err)).not.toContain("429");
  });

  it("TD-0414: lỗi khác qua bộ định dạng chung — không render `message` thô", () => {
    const interrupted = "Phiên trả lời bị gián đoạn — vui lòng thử lại.";
    // Lỗi mạng của trình duyệt (tiếng Anh) ⇒ câu tiếng Việt của màn, không "Failed to fetch".
    expect(friendlyStreamError(new TypeError("Failed to fetch"))).toBe(interrupted);
    // 500 không có thân canonical ⇒ câu chung, KHÔNG "500 Server Error".
    expect(friendlyStreamError(new ApiError(500, "Server Error", "boom"))).toBe(interrupted);
    // Thân canonical có `detail` do backend soạn ⇒ hiện đúng chữ đó.
    expect(friendlyStreamError(new ApiError(503, "Unavailable", JSON.stringify({ detail: "Kho tri thức đang bảo trì." }))))
      .toBe("Kho tri thức đang bảo trì.");
  });
});
