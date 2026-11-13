import { describe, expect, it } from "vitest";
import {
  requireV2Path, safeV2DownloadUrl, v2DownloadUrl, v2TicketedWebSocketUrl, v2WebSocketUrl,
} from "./v2ResourceUrl";

describe("Portal v2 resource URLs", () => {
  it("accepts relative BFF paths and preserves download query", () => {
    expect(requireV2Path("/v2/setup/skills/a/stream?ticket=x")).toBe("/v2/setup/skills/a/stream?ticket=x");
    expect(v2DownloadUrl("/v2/setup/skills/a/file?key=x"))
      .toBe("/bff/api/v2/setup/skills/a/file?key=x");
    expect(v2WebSocketUrl("/v2/sessions/s/browser?ticket=x"))
      .toMatch(/^ws:\/\/[^/]+\/api\/v2\/sessions\/s\/browser\?ticket=x$/);
  });

  // Review Pass 5 (T-36 / ADR-0068): tải phải đi qua BFF. Link trỏ thẳng core
  // (`/api/...`) sẽ 401 `missing bearer token` vì trình duyệt không còn token —
  // đây là test đỏ-khi-gỡ của bản vá đó.
  it("tải đi qua BFF, KHÔNG trỏ thẳng core và KHÔNG mang token trên URL", () => {
    const url = v2DownloadUrl("/v2/setup/skills/a/recordings/b/test-run/file?name=out.xlsx");
    expect(url.startsWith("/bff/api/")).toBe(true);
    expect(url.startsWith("/api/")).toBe(false);
    expect(url).not.toContain("t=");
    expect(url).not.toContain("token");
  });

  it.each([
    "/skills/a/stream",
    "/runs/1",
    "ws://localhost:8000/api/v2/sessions/1/browser",
    "https://example.com/v2/file",
    "//example.com/v2/file",
    "/v2\\evil",
    "/v2/../v1/file",
    "/v2/%2e%2e/v1/file",
    "/v2/%2f../v1/file",
  ])("rejects non-BFF URL %s", (url) => {
    expect(() => requireV2Path(url)).toThrow("Invalid Portal v2 resource URL");
    expect(() => v2WebSocketUrl(url)).toThrow("Invalid Portal v2 resource URL");
    expect(() => v2DownloadUrl(url)).toThrow("Invalid Portal v2 resource URL");
  });

  it("hides invalid nested download links", () => {
    expect(safeV2DownloadUrl("/v1/file")).toBeNull();
    expect(safeV2DownloadUrl("https://example.com/file")).toBeNull();
    expect(safeV2DownloadUrl("/v2/file")).toBe("/bff/api/v2/file");
  });

  // TD-0148: vé ngắn hạn là cách DUY NHẤT xác thực WS — token đăng nhập không bao giờ nằm
  // trên URL WS (lọt access log / lịch sử trình duyệt). Đỏ khi gỡ helper.
  it("gắn vé vào URL WS và bỏ mọi token đăng nhập", () => {
    const url = v2TicketedWebSocketUrl("/v2/sessions/s/browser?token=jwt.leak", "tk-1");
    expect(url).toMatch(/^ws:\/\/[^/]+\/api\/v2\/sessions\/s\/browser\?ticket=tk-1$/);
    expect(url).not.toContain("token");
    expect(v2TicketedWebSocketUrl("/v2/setup/skills/a/recordings/r/stream", "a b"))
      .toMatch(/\/stream\?ticket=a(\+|%20)b$/);
  });

  it("không có vé ⇒ ném lỗi (không bao giờ mở WS không xác thực hay bằng token)", () => {
    expect(() => v2TicketedWebSocketUrl("/v2/sessions/s/browser", "")).toThrow();
  });
});
