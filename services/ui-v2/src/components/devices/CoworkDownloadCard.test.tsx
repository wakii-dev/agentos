/**
 * Thẻ "Tải RAI Cowork" (spec cowork-appcenter-distribution R-6):
 *  • 3 nền tảng (macOS, Windows, iPhone/iPad), mỗi nền tảng version + ghi chú + nút tải;
 *  • loading / chưa có bản (version_id null) / lỗi theo mã;
 *  • bấm tải ⇒ lấy link LÚC BẤM rồi mở tab mới; lỗi ⇒ đóng tab, nói lý do;
 *  • không còn khối SHA-256 (OQ-8); ghi chú là chữ thuần (không render HTML).
 * Mạng chặn ở `fetch` (đi qua `lib/http` thật) để khoá cả đường /bff/api.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { CoworkDownloadCard } from "@/components/devices/CoworkDownloadCard";

const VID = "3a25aaaa-bbbb-cccc-dddd-eeeeeeeeeeee";
const LINK = "https://download.example.com/RAI-Cowork-1.0.3.zip";

type Latest = Record<string, unknown>;
const release = (platform: string, over: Latest = {}): Latest => ({
  platform, version_id: VID, version: "1.0.3", version_code: 9, release_notes: "Sửa lỗi\nThêm tính năng",
  is_force: false, show_popup: false, update_available: false, ...over,
});
const none = (platform: string): Latest => release(platform, { version_id: null, version: null, version_code: null, release_notes: null });

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const coded = (status: number, code: string) => json({ detail: { code, message: "chữ server" } }, status);

let fetchMock: ReturnType<typeof vi.fn>;
let latestBy: Record<string, () => Response>;
let linkResponse: () => Response;

function renderCard() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <CoworkDownloadCard />
    </QueryClientProvider>,
  );
}

const urlOf = (input: unknown) => String(input instanceof Request ? input.url : input);
const row = (name: string) => screen.getByRole("heading", { name }).closest("li") as HTMLElement;

beforeEach(() => {
  latestBy = { macos: () => json(release("macos")), windows: () => json(none("windows")), ios: () => json(release("ios")) };
  linkResponse = () => json({ url: LINK });
  fetchMock = vi.fn(async (input: unknown) => {
    const url = urlOf(input);
    if (url.includes("/download-link")) return linkResponse();
    const platform = new URL(url, "http://x").searchParams.get("platform") ?? "";
    return latestBy[platform]();
  });
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => vi.unstubAllGlobals());

describe("CoworkDownloadCard", () => {
  it("gọi /bff/api/cowork/releases/latest cho đủ 3 nền tảng, hiện version + ghi chú + nút, không có SHA-256", async () => {
    renderCard();
    await screen.findAllByRole("button", { name: /Tải RAI Cowork 1\.0\.3/ });
    const called = fetchMock.mock.calls.map((c) => urlOf(c[0]));
    for (const p of ["macos", "windows", "ios"]) {
      expect(called.some((u) => u.includes(`/bff/api/cowork/releases/latest?platform=${p}`))).toBe(true);
    }
    const mac = row("macOS");
    expect(within(mac).getByText("Bản 1.0.3")).toBeTruthy();
    expect(within(mac).getByText(/Sửa lỗi/)).toBeTruthy();
    expect(within(row("iPhone / iPad")).getByRole("button", { name: "Tải RAI Cowork 1.0.3 cho iPhone / iPad" })).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/SHA-256|sha256/i);
    // Chưa bấm thì chưa lấy link.
    expect(called.some((u) => u.includes("/download-link"))).toBe(false);
  });

  it("version_id null ⇒ 'chưa có bản phát hành', không có nút", async () => {
    renderCard();
    expect(await screen.findByText("Chưa có bản phát hành cho Windows.")).toBeTruthy();
    expect(within(row("Windows")).queryByRole("button")).toBeNull();
  });

  it("ghi chú phát hành là chữ thuần — HTML không được render", async () => {
    latestBy.macos = () => json(release("macos", { release_notes: "<img src=x onerror=alert(1)>" }));
    renderCard();
    expect(await screen.findByText("<img src=x onerror=alert(1)>")).toBeTruthy();
    expect(document.querySelector("img")).toBeNull();
  });

  it("đang tải ⇒ spinner theo nền tảng", async () => {
    fetchMock.mockImplementation(() => new Promise(() => {}));
    renderCard();
    expect(await screen.findByText("Đang kiểm bản mới nhất cho macOS…")).toBeTruthy();
  });

  it.each([
    [503, "cowork_release_not_configured", /chưa cấu hình nguồn phát hành/],
    [502, "cowork_release_source_failed", /Chưa đọc được thông tin bản phát hành/],
  ])("lỗi %s %s ⇒ câu theo mã + chi tiết kỹ thuật, không có nút", async (status, code, text) => {
    latestBy.macos = () => coded(status, code);
    renderCard();
    const alert = await within(await waitFor(() => row("macOS"))).findByRole("alert");
    expect(alert.textContent).toMatch(text);
    expect(alert.textContent).toContain(`${code} · HTTP ${status}`);
    expect(alert.textContent).not.toContain("chữ server");
    expect(within(row("macOS")).queryByRole("button")).toBeNull();
  });

  it("bấm tải ⇒ mở tab ngay, lấy link lúc bấm rồi điều hướng tab tới link", async () => {
    const tab = { opener: {} as unknown, location: { replace: vi.fn() }, close: vi.fn() };
    const open = vi.spyOn(window, "open").mockReturnValue(tab as unknown as Window);
    renderCard();
    fireEvent.click(await within(await waitFor(() => row("macOS"))).findByRole("button"));
    expect(open).toHaveBeenCalledWith("about:blank", "_blank");
    await waitFor(() => expect(tab.location.replace).toHaveBeenCalledWith(LINK));
    expect(tab.opener).toBeNull();
    const linkCall = fetchMock.mock.calls.find((c) => urlOf(c[0]).includes("/download-link"));
    expect(urlOf(linkCall?.[0])).toContain(`/bff/api/cowork/releases/${VID}/download-link?platform=macos`);
    expect((linkCall?.[1] as RequestInit).cache).toBe("no-store");
    open.mockRestore();
  });

  it("popup bị chặn ⇒ mở link bằng window.open noopener", async () => {
    const open = vi.spyOn(window, "open").mockReturnValue(null);
    renderCard();
    fireEvent.click(await within(await waitFor(() => row("macOS"))).findByRole("button"));
    await waitFor(() => expect(open).toHaveBeenCalledWith(LINK, "_blank", "noopener,noreferrer"));
    open.mockRestore();
  });

  it("link bị từ chối (502) ⇒ đóng tab, báo lỗi theo mã", async () => {
    linkResponse = () => coded(502, "cowork_release_link_rejected");
    const tab = { opener: {}, location: { replace: vi.fn() }, close: vi.fn() };
    const open = vi.spyOn(window, "open").mockReturnValue(tab as unknown as Window);
    renderCard();
    fireEvent.click(await within(await waitFor(() => row("macOS"))).findByRole("button"));
    const alert = await within(row("macOS")).findByRole("alert");
    expect(alert.textContent).toMatch(/Link tải không nằm trong danh sách cho phép/);
    expect(tab.close).toHaveBeenCalled();
    expect(tab.location.replace).not.toHaveBeenCalled();
    open.mockRestore();
  });

  it("link scheme lạ từ server ⇒ không mở, đóng tab", async () => {
    linkResponse = () => json({ url: "javascript:alert(1)" });
    const tab = { opener: {}, location: { replace: vi.fn() }, close: vi.fn() };
    const open = vi.spyOn(window, "open").mockReturnValue(tab as unknown as Window);
    renderCard();
    fireEvent.click(await within(await waitFor(() => row("macOS"))).findByRole("button"));
    await within(row("macOS")).findByRole("alert");
    expect(tab.close).toHaveBeenCalled();
    expect(tab.location.replace).not.toHaveBeenCalled();
    open.mockRestore();
  });
  it("bản đã cũ (409) ⇒ đóng tab, báo lỗi và đọc lại bản mới nhất", async () => {
    linkResponse = () => coded(409, "cowork_release_version_not_latest");
    const tab = { opener: {}, location: { replace: vi.fn() }, close: vi.fn() };
    const open = vi.spyOn(window, "open").mockReturnValue(tab as unknown as Window);
    renderCard();
    fireEvent.click(await within(await waitFor(() => row("macOS"))).findByRole("button"));
    const alert = await within(row("macOS")).findByRole("alert");
    expect(alert.textContent).toMatch(/Vừa có bản mới hơn/);
    expect(tab.close).toHaveBeenCalled();
    const latestMac = () => fetchMock.mock.calls.filter((c) => urlOf(c[0]).includes("latest?platform=macos")).length;
    await waitFor(() => expect(latestMac()).toBe(2));
    open.mockRestore();
  });
});
