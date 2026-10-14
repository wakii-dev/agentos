import { describe, expect, it } from "vitest";
import { requireV2Path, safeV2DownloadUrl, v2DownloadUrl, v2WebSocketUrl } from "./v2ResourceUrl";

describe("Portal v2 resource URLs", () => {
  it("accepts relative BFF paths and preserves download query", () => {
    expect(requireV2Path("/v2/setup/agents/a/stream?ticket=x")).toBe("/v2/setup/agents/a/stream?ticket=x");
    expect(v2DownloadUrl("/v2/setup/agents/a/file?key=x", "secret"))
      .toBe("/api/v2/setup/agents/a/file?key=x&t=secret");
    expect(v2WebSocketUrl("/v2/sessions/s/browser?ticket=x"))
      .toMatch(/^ws:\/\/[^/]+\/api\/v2\/sessions\/s\/browser\?ticket=x$/);
  });

  it.each([
    "/v1/agents/a/stream",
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
    expect(() => v2DownloadUrl(url, null)).toThrow("Invalid Portal v2 resource URL");
  });

  it("hides invalid nested download links", () => {
    expect(safeV2DownloadUrl("/v1/file", null)).toBeNull();
    expect(safeV2DownloadUrl("https://example.com/file", null)).toBeNull();
    expect(safeV2DownloadUrl("/v2/file", null)).toBe("/api/v2/file");
  });
});
