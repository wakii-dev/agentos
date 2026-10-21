import { describe, expect, it } from "vitest";
import { isValidSessionId } from "@/lib/sessionId";

describe("isValidSessionId", () => {
  it("chấp nhận uuid / nanoid hợp lệ", () => {
    expect(isValidSessionId("550e8400-e29b-41d4-a716-446655440000")).toBe(true);
    expect(isValidSessionId("V1StGXR8_Z5jdHi6B-myT")).toBe(true);
    expect(isValidSessionId("abc123")).toBe(true);
  });

  it("từ chối ID thiếu (undefined/null/rỗng)", () => {
    expect(isValidSessionId(undefined)).toBe(false);
    expect(isValidSessionId(null)).toBe(false);
    expect(isValidSessionId("")).toBe(false);
  });

  it("từ chối ký tự nguy hiểm / path-traversal", () => {
    expect(isValidSessionId("..")).toBe(false);
    expect(isValidSessionId("foo/bar")).toBe(false);
    expect(isValidSessionId("foo.bar")).toBe(false);
    expect(isValidSessionId("has space")).toBe(false);
    expect(isValidSessionId("<script>")).toBe(false);
  });

  it("từ chối ID dài bất thường (> 128 ký tự)", () => {
    expect(isValidSessionId("a".repeat(128))).toBe(true);
    expect(isValidSessionId("a".repeat(129))).toBe(false);
  });

  // TD-0535: `/workflows/new/run` khớp cả `/workflows/:id/run` lẫn
  // `/workflows/new/:sessionId` — đoạn route dành riêng không phải mã phiên.
  it("từ chối đoạn route dành riêng (run/detail/new/drafts), kể cả khác hoa thường", () => {
    for (const reserved of ["run", "detail", "new", "drafts", "RUN", "Drafts"]) {
      expect(isValidSessionId(reserved)).toBe(false);
    }
    expect(isValidSessionId("run-1")).toBe(true);
    expect(isValidSessionId("newest")).toBe(true);
  });
});
