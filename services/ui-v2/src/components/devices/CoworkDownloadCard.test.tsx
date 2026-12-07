/**
 * Thẻ "Tải RAI Cowork" (spec cowork-windows R-13):
 *
 *  • feed có ⇒ nút tải đúng URL của nền tảng, kèm version + SHA-256 + lệnh kiểm;
 *  • feed 404 / trang HTML / thiếu nền tảng / thiếu sha256 ⇒ câu fail-loud, KHÔNG có nút;
 *  • hệ điều hành chưa hỗ trợ ⇒ câu riêng, không gọi feed.
 *
 * Mạng chặn ở `fetch` (đi qua `lib/http` thật) để khoá cả path cùng origin.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { CoworkDownloadCard, COWORK_FEED_MISSING, COWORK_UNSUPPORTED_OS } from "@/components/devices/CoworkDownloadCard";
import { t } from "@/lib/i18n";
import { readClientPlatform } from "@/lib/coworkDownload";

vi.mock("@/lib/coworkDownload", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/coworkDownload")>();
  return { ...actual, readClientPlatform: vi.fn() };
});

const SHA = "0123456789abcdef".repeat(4);
const WIN_FILE = "RAI Cowork_0.2.0_x64-setup.exe";
const WIN_URL = "/cowork/updates/windows-x86_64/RAI%20Cowork_0.2.0_x64-setup.exe";

const feed = (platforms: Record<string, unknown>) =>
  ({ version: "0.2.0", notes: "", pub_date: "2026-10-22T08:00:00Z", platforms });
const entry = (over: Record<string, unknown> = {}) =>
  ({ url: WIN_URL, signature: "sig", download_url: WIN_URL, sha256: SHA, ...over });

let fetchMock: ReturnType<typeof vi.fn>;

function respond(body: string, status: number, contentType: string) {
  fetchMock.mockResolvedValue(new Response(body, { status, headers: { "content-type": contentType } }));
}

function renderCard() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <CoworkDownloadCard />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  fetchMock = vi.fn();
  vi.stubGlobal("fetch", fetchMock);
  vi.mocked(readClientPlatform).mockReturnValue({ uaDataPlatform: "Windows" });
});
afterEach(() => vi.unstubAllGlobals());

describe("CoworkDownloadCard — feed hợp lệ", () => {
  it("Windows: nút tải trỏ download_url, hiện version và SHA-256, kèm lệnh Get-FileHash", async () => {
    respond(JSON.stringify(feed({ "windows-x86_64": entry() })), 200, "application/json");
    renderCard();

    const link = await screen.findByRole("link", { name: /Tải RAI Cowork 0\.2\.0 cho Windows/ });
    expect(link.getAttribute("href")).toBe(WIN_URL);
    expect(link.getAttribute("download")).toBe(WIN_FILE);
    expect(screen.getByText(SHA)).toBeTruthy();
    expect(screen.getByText(`Get-FileHash ".\\${WIN_FILE}" -Algorithm SHA256`)).toBeTruthy();
    expect(fetchMock.mock.calls[0]![0]).toBe("/cowork/updates/windows-x86_64/latest.json");
  });

  it("macOS: đọc feed darwin-aarch64 và gợi ý shasum -a 256", async () => {
    vi.mocked(readClientPlatform).mockReturnValue({ uaDataPlatform: "macOS" });
    const dmg = "/cowork/updates/darwin-aarch64/RAI%20Cowork_0.2.0_aarch64.dmg";
    respond(JSON.stringify(feed({ "darwin-aarch64": entry({ download_url: dmg }) })), 200, "application/json");
    renderCard();

    const link = await screen.findByRole("link", { name: /cho macOS \(Mac chip Apple\)/ });
    expect(link.getAttribute("href")).toBe(dmg);
    expect(screen.getByText('shasum -a 256 "RAI Cowork_0.2.0_aarch64.dmg"')).toBeTruthy();
    expect(fetchMock.mock.calls[0]![0]).toBe("/cowork/updates/darwin-aarch64/latest.json");
  });
});

describe("CoworkDownloadCard — fail-loud, không có nút", () => {
  const broken: Array<[string, string, number, string, string]> = [
    ["feed 404", "not found", 404, "text/plain", "COWORK_FEED_MISSING · HTTP 404"],
    ["trang Portal HTML (CI hôm nay)", "<!doctype html><html></html>", 200, "text/html", "COWORK_FEED_NOT_JSON · HTTP 200"],
    ["feed không có nền tảng Windows", JSON.stringify(feed({ "darwin-aarch64": entry() })), 200, "application/json", "COWORK_FEED_NO_PLATFORM"],
    ["feed cũ thiếu sha256", JSON.stringify(feed({ "windows-x86_64": entry({ sha256: undefined }) })), 200, "application/json", "COWORK_FEED_NO_INSTALLER"],
    ["feed cũ thiếu download_url", JSON.stringify(feed({ "windows-x86_64": entry({ download_url: undefined }) })), 200, "application/json", "COWORK_FEED_NO_INSTALLER"],
  ];

  it.each(broken)("%s ⇒ thông báo rõ + mã kỹ thuật ổn định, không link", async (_name, body, status, ct, code) => {
    respond(body, status, ct);
    renderCard();

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain(t(COWORK_FEED_MISSING));
    const details = alert.querySelector("details");
    expect(details, "mã kỹ thuật phải nằm trong <details> thu gọn").not.toBeNull();
    expect(details!.hasAttribute("open")).toBe(false);
    expect(details!.querySelector("summary")!.textContent).toBe("Chi tiết kỹ thuật");
    expect(details!.textContent).toContain(code);
    expect(alert.querySelector(":scope > p")!.textContent).not.toContain(code);
    expect(screen.queryByRole("link")).toBeNull();
  });
});

describe("CoworkDownloadCard — hệ điều hành chưa hỗ trợ", () => {
  it("Linux/điện thoại: câu riêng, không gọi feed, không nút", () => {
    vi.mocked(readClientPlatform).mockReturnValue({ uaDataPlatform: "Linux" });
    renderCard();

    expect(screen.getByText(t(COWORK_UNSUPPORTED_OS))).toBeTruthy();
    expect(fetchMock).not.toHaveBeenCalled();
    expect(screen.queryByRole("link")).toBeNull();
  });
});
