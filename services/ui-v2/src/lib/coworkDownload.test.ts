/**
 * Feed tải RAI Cowork (spec cowork-windows R-13): chọn nền tảng theo hệ điều hành,
 * gọi feed CÙNG ORIGIN (không qua `/bff`), và fail-loud khi feed thiếu / không
 * phải JSON / thiếu nền tảng / thiếu bộ cài — không bao giờ rơi về `url` của updater.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  CoworkFeedError, coworkDownloadApi, coworkFeedErrorDetail, coworkFeedPath, detectCoworkTarget,
  parseCoworkFeed,
} from "@/lib/coworkDownload";

const SHA = "a".repeat(64);
const WIN_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0 Safari/537.36";
const MAC_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15";
const IPAD_UA = "Mozilla/5.0 (iPad; CPU OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148";
const LINUX_UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0 Safari/537.36";

function feed(platforms: Record<string, unknown>, over: Record<string, unknown> = {}) {
  return { version: "0.2.0", notes: "", pub_date: "2026-10-22T08:00:00Z", platforms, ...over };
}

function winEntry(over: Record<string, unknown> = {}) {
  return {
    url: "/cowork/updates/windows-x86_64/RAI%20Cowork_0.2.0_x64-setup.exe",
    signature: "sig",
    download_url: "/cowork/updates/windows-x86_64/RAI%20Cowork_0.2.0_x64-setup.exe",
    sha256: SHA,
    ...over,
  };
}

describe("detectCoworkTarget — hệ điều hành → nền tảng feed", () => {
  it("userAgentData.platform (Chromium) thắng UA", () => {
    expect(detectCoworkTarget({ uaDataPlatform: "Windows", userAgent: MAC_UA })).toBe("windows-x86_64");
    expect(detectCoworkTarget({ uaDataPlatform: "macOS", userAgent: WIN_UA })).toBe("darwin-aarch64");
    expect(detectCoworkTarget({ uaDataPlatform: "Linux", userAgent: WIN_UA })).toBeNull();
    expect(detectCoworkTarget({ uaDataPlatform: "Android" })).toBeNull();
  });

  it("không có userAgentData thì đọc UA (Safari/Firefox)", () => {
    expect(detectCoworkTarget({ userAgent: WIN_UA })).toBe("windows-x86_64");
    expect(detectCoworkTarget({ userAgent: MAC_UA })).toBe("darwin-aarch64");
  });

  it("iPad/iPhone (UA có 'Mac OS X') và Linux là chưa hỗ trợ", () => {
    expect(detectCoworkTarget({ userAgent: IPAD_UA })).toBeNull();
    expect(detectCoworkTarget({ userAgent: LINUX_UA })).toBeNull();
    expect(detectCoworkTarget({})).toBeNull();
  });
});

describe("parseCoworkFeed — kiểm hình feed", () => {
  it("feed hợp lệ ⇒ version, download_url, sha256 và tên file của đúng nền tảng", () => {
    const r = parseCoworkFeed(feed({ "windows-x86_64": winEntry({ sha256: SHA.toUpperCase() }) }), "windows-x86_64");
    expect(r).toMatchObject({
      target: "windows-x86_64",
      version: "0.2.0",
      downloadUrl: "/cowork/updates/windows-x86_64/RAI%20Cowork_0.2.0_x64-setup.exe",
      sha256: SHA,
      fileName: "RAI Cowork_0.2.0_x64-setup.exe",
    });
  });

  const cases: Array<[string, unknown, string]> = [
    ["không phải object", "<html>", "invalid"],
    ["thiếu version", feed({ "windows-x86_64": winEntry() }, { version: "" }), "invalid"],
    ["thiếu platforms", { version: "0.2.0" }, "invalid"],
    ["không có nền tảng", feed({ "darwin-aarch64": winEntry() }), "no_platform"],
    ["feed cũ thiếu download_url", feed({ "windows-x86_64": winEntry({ download_url: undefined }) }), "no_installer"],
    ["feed cũ thiếu sha256", feed({ "windows-x86_64": winEntry({ sha256: undefined }) }), "no_installer"],
    ["sha256 không phải 64 hex", feed({ "windows-x86_64": winEntry({ sha256: "abc" }) }), "invalid"],
    ["download_url http", feed({ "windows-x86_64": winEntry({ download_url: "http://x.test/a.exe" }) }), "invalid"],
    ["download_url protocol-relative", feed({ "windows-x86_64": winEntry({ download_url: "//evil.test/a.exe" }) }), "invalid"],
    ["download_url javascript:", feed({ "windows-x86_64": winEntry({ download_url: "javascript:alert(1)" }) }), "invalid"],
  ];
  it.each(cases)("%s ⇒ CoworkFeedError(%s)", (_name, raw, kind) => {
    let err: unknown;
    try {
      parseCoworkFeed(raw, "windows-x86_64");
    } catch (e) {
      err = e;
    }
    expect(err).toBeInstanceOf(CoworkFeedError);
    expect((err as CoworkFeedError).kind).toBe(kind);
  });

  it("feed có thêm trường `commit` (pipeline phát hành, spec cowork-release-pipeline §7) vẫn đọc đúng", () => {
    const entry = { url: "https://x.test/rai.app.tar.gz", signature: "s", download_url: "/cowork/updates/darwin-aarch64/rai.dmg", sha256: SHA };
    const r = parseCoworkFeed(feed({ "darwin-aarch64": entry }, { commit: "b".repeat(40) }), "darwin-aarch64");
    expect(r).toMatchObject({ target: "darwin-aarch64", version: "0.2.0", downloadUrl: entry.download_url, sha256: SHA, fileName: "rai.dmg" });
  });

  it("KHÔNG rơi về `url` của updater khi thiếu download_url (macOS .tar.gz không phải bộ cài)", () => {
    const entry = { url: "https://x.test/RAI.app.tar.gz", signature: "s" };
    expect(() => parseCoworkFeed(feed({ "darwin-aarch64": entry }), "darwin-aarch64")).toThrow(CoworkFeedError);
  });
});

function response(body: string, status: number, contentType: string): Response {
  return new Response(body, { status, headers: { "content-type": contentType } });
}

describe("coworkDownloadApi.latest — feed cùng origin qua lib/http", () => {
  let fetchMock: ReturnType<typeof vi.fn>;
  beforeEach(() => {
    fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
  });
  afterEach(() => vi.unstubAllGlobals());

  it("gọi đúng /cowork/updates/<target>/latest.json (không prefix /bff) và trả bản phát hành", async () => {
    fetchMock.mockResolvedValue(
      response(JSON.stringify(feed({ "windows-x86_64": winEntry() })), 200, "application/json"),
    );
    const r = await coworkDownloadApi.latest("windows-x86_64");
    expect(fetchMock.mock.calls[0]![0]).toBe("/cowork/updates/windows-x86_64/latest.json");
    expect(coworkFeedPath("darwin-aarch64")).toBe("/cowork/updates/darwin-aarch64/latest.json");
    expect(r.version).toBe("0.2.0");
    expect(r.sha256).toBe(SHA);
  });

  it("404 ⇒ missing", async () => {
    fetchMock.mockResolvedValue(response("not found", 404, "text/plain"));
    const err = await coworkDownloadApi.latest("windows-x86_64").catch((e: unknown) => e);
    expect(err).toMatchObject({ kind: "missing", status: 404 });
    expect(coworkFeedErrorDetail(err)).toBe(
      "COWORK_FEED_MISSING · HTTP 404 · GET /cowork/updates/windows-x86_64/latest.json",
    );
  });

  it("200 text/html (CI hôm nay trả trang Portal) ⇒ not_json, nêu content-type", async () => {
    fetchMock.mockResolvedValue(response("<!doctype html><html></html>", 200, "text/html"));
    const err = await coworkDownloadApi.latest("windows-x86_64").catch((e: unknown) => e);
    expect(err).toMatchObject({ kind: "not_json", status: 200, code: "COWORK_FEED_NOT_JSON" });
    expect(coworkFeedErrorDetail(err)).toBe(
      "COWORK_FEED_NOT_JSON · HTTP 200 · GET /cowork/updates/windows-x86_64/latest.json · content-type text/html",
    );
  });

  it("lỗi mạng ⇒ unavailable, chi tiết là mã ổn định (không chép thông điệp lỗi gốc)", async () => {
    fetchMock.mockRejectedValue(new TypeError("secret-ish internal text"));
    const err = await coworkDownloadApi.latest("windows-x86_64").catch((e: unknown) => e);
    expect(err).toMatchObject({ kind: "unavailable", status: null });
    expect(coworkFeedErrorDetail(err)).toBe(
      "COWORK_FEED_UNAVAILABLE · GET /cowork/updates/windows-x86_64/latest.json · lỗi mạng",
    );
    expect(coworkFeedErrorDetail(new Error("x"))).toBe("COWORK_FEED_UNKNOWN");
  });

  it("500 ⇒ unavailable (không đá về /login cả khi 401)", async () => {
    fetchMock.mockResolvedValue(response("boom", 500, "text/plain"));
    await expect(coworkDownloadApi.latest("windows-x86_64")).rejects.toMatchObject({ kind: "unavailable", status: 500 });
    fetchMock.mockResolvedValue(response("", 401, "text/plain"));
    await expect(coworkDownloadApi.latest("windows-x86_64")).rejects.toMatchObject({ kind: "unavailable" });
  });
});
