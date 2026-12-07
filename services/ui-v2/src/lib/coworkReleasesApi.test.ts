/**
 * spec cowork-appcenter-distribution R-5/R-6 — client bản phát hành RAI Cowork: đường + query đúng
 * hợp đồng §Design 3 (qua `call`, scope core = /bff/api), link không cache, scheme lạ ⇒ chặn,
 * mã lỗi `{"detail":{"code"}}` ⇒ câu theo mã.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, noPermissionMessage } from "@/lib/http";

const callMock = vi.fn();
vi.mock("@/lib/http", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/http")>();
  return { ...actual, call: (...args: unknown[]) => callMock(...args) };
});

const {
  COWORK_LINK_SCHEME_REJECTED, CoworkLinkSchemeError, coworkReleaseErrorCode, coworkReleaseErrorDetail,
  coworkReleaseErrorMessage, coworkReleasesApi, isOpenableDownloadUrl,
} = await import("@/lib/coworkReleasesApi");

const VID = "3a25aaaa-bbbb-cccc-dddd-eeeeeeeeeeee";
const apiError = (status: number, code: string) =>
  new ApiError(status, "x", JSON.stringify({ detail: { code, message: "chữ server" } }));

beforeEach(() => callMock.mockReset());

describe("coworkReleasesApi", () => {
  it("latest: GET /cowork/releases/latest?platform=… (scope core mặc định)", async () => {
    callMock.mockResolvedValue({ platform: "ios", version_id: null });
    await coworkReleasesApi.latest("ios");
    expect(callMock).toHaveBeenCalledWith("/cowork/releases/latest?platform=ios");
  });

  it("downloadLink: đúng đường, no-store, trả url https", async () => {
    callMock.mockResolvedValue({ url: "https://download.example.com/a.zip" });
    await expect(coworkReleasesApi.downloadLink(VID, "macos")).resolves.toEqual({ url: "https://download.example.com/a.zip" });
    expect(callMock).toHaveBeenCalledWith(
      `/cowork/releases/${VID}/download-link?platform=macos`,
      { cache: "no-store" },
    );
  });

  it("downloadLink iOS: nhận itms-services", async () => {
    const url = "itms-services://?action=download-manifest&url=https://download.example.com/m.plist";
    callMock.mockResolvedValue({ url });
    await expect(coworkReleasesApi.downloadLink(VID, "ios")).resolves.toEqual({ url });
  });

  it.each([
    ["javascript:alert(1)", "windows"],
    ["http://download.example.com/a.exe", "windows"],
    ["itms-services://?action=download-manifest&url=https://x/m.plist", "macos"],
    ["không phải url", "macos"],
  ] as const)("downloadLink chặn link %s cho %s (fail-closed)", async (url, platform) => {
    callMock.mockResolvedValue({ url });
    await expect(coworkReleasesApi.downloadLink(VID, platform)).rejects.toBeInstanceOf(CoworkLinkSchemeError);
  });

  it("downloadLink thiếu url ⇒ chặn", async () => {
    callMock.mockResolvedValue({});
    await expect(coworkReleasesApi.downloadLink(VID, "windows")).rejects.toBeInstanceOf(CoworkLinkSchemeError);
  });

  it("isOpenableDownloadUrl: https mọi nền tảng, itms-services chỉ iOS", () => {
    expect(isOpenableDownloadUrl("https://a.example.com/x", "windows")).toBe(true);
    expect(isOpenableDownloadUrl("itms-services://?url=https://a", "ios")).toBe(true);
    expect(isOpenableDownloadUrl("itms-services://?url=https://a", "windows")).toBe(false);
  });
});

describe("lỗi theo mã", () => {
  it("đọc detail.code; body lạ ⇒ null", () => {
    expect(coworkReleaseErrorCode(apiError(503, "cowork_release_not_configured"))).toBe("cowork_release_not_configured");
    expect(coworkReleaseErrorCode(new ApiError(500, "x", "<html>"))).toBeNull();
    expect(coworkReleaseErrorCode(new Error("x"))).toBeNull();
    expect(coworkReleaseErrorCode(new CoworkLinkSchemeError())).toBe(COWORK_LINK_SCHEME_REJECTED);
  });

  it("mỗi mã ra một câu riêng, không chép chữ server", () => {
    const msgs = [
      coworkReleaseErrorMessage(apiError(503, "cowork_release_not_configured")),
      coworkReleaseErrorMessage(apiError(502, "cowork_release_source_failed")),
      coworkReleaseErrorMessage(apiError(502, "cowork_release_link_rejected")),
      coworkReleaseErrorMessage(apiError(400, "cowork_release_bad_platform")),
      coworkReleaseErrorMessage(new Error("network")),
    ];
    expect(new Set(msgs).size).toBe(5);
    expect(msgs.some((m) => m.includes("chữ server"))).toBe(false);
    expect(coworkReleaseErrorMessage(apiError(400, "cowork_release_bad_version_id"))).toBe(msgs[3]);
    expect(coworkReleaseErrorMessage(new CoworkLinkSchemeError())).toBe(msgs[2]);
  });

  it("403 cổng quyền ⇒ câu thiếu quyền chung", () => {
    const denied = new ApiError(403, "Forbidden", JSON.stringify({ code: "PERMISSION_DENIED", permission: "devices.link" }));
    expect(coworkReleaseErrorMessage(denied)).toBe(noPermissionMessage());
  });

  it("chi tiết kỹ thuật = mã + HTTP status", () => {
    expect(coworkReleaseErrorDetail(apiError(502, "cowork_release_source_failed"))).toBe("cowork_release_source_failed · HTTP 502");
    expect(coworkReleaseErrorDetail(new Error("x"))).toBe("unknown");
  });
});
