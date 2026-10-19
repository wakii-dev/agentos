/**
 * Test trang Cài đặt cá nhân.
 *
 * Điều quan trọng nhất ở đây là **không bày tính năng không có**: không có công
 * tắc MFA/SSO/chủ đề giả, FPT Chat chỉ đọc, và `teams`/`zalo` vẫn được gửi
 * `false` để giữ đúng contract 4 boolean của backend.
 *
 * LƯU Ý MÔI TRƯỜNG: jsdom của repo này **không** cung cấp `localStorage` (đã
 * kiểm trên `ci` HEAD sạch: `src/lib/authToken.test.ts` đỏ 10/10 vì đúng lý do
 * đó — nợ TD ghi trong handoff, không sửa trong phạm vi việc này). Nên test tự
 * gắn một bản `localStorage` trong RAM để vẫn kiểm được hành vi lưu ngôn ngữ.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApiError } from "@/lib/http";
import { api } from "@/lib/api";
import { meApi } from "@/lib/adminApi";
import { LOCALE_KEY } from "@/lib/authToken";
import { SettingsPage } from "@/pages/Settings";

vi.mock("@/lib/adminApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/adminApi")>();
  return {
    ...actual,
    meApi: { getNotificationChannels: vi.fn(), setNotificationChannels: vi.fn(), getIdentity: vi.fn() },
  };
});

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, api: { ...actual.api, me: vi.fn(), isAuthed: vi.fn(() => true) } };
});

/** `localStorage` tối giản trong RAM (jsdom ở repo này không có sẵn). */
function installMemoryLocalStorage(): void {
  const store = new Map<string, string>();
  const stub: Pick<Storage, "getItem" | "setItem" | "removeItem" | "clear"> = {
    getItem: (k: string) => store.get(k) ?? null,
    setItem: (k: string, v: string) => void store.set(k, String(v)),
    removeItem: (k: string) => void store.delete(k),
    clear: () => store.clear(),
  };
  Object.defineProperty(globalThis, "localStorage", { value: stub, configurable: true, writable: true });
}

function renderWithClient() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <SettingsPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  installMemoryLocalStorage();
  vi.mocked(api.me).mockResolvedValue({
    id: "u1", username: "finance.lead", name: "Lê Tài Chính", email: "finance.lead@local",
    roles: ["finance.tax_lead"], capabilities: ["runs.read"],
  });
  vi.mocked(meApi.getNotificationChannels).mockResolvedValue({
    in_app: true, email: false, teams: false, zalo: false, fptchat: { enabled: true, configured: false },
  });
  vi.mocked(meApi.getIdentity).mockResolvedValue({
    provider: "keycloak", account_url: "https://keycloak.example.test/realms/agentos/account",
  });
  vi.mocked(meApi.setNotificationChannels).mockResolvedValue({ ok: true });
});

describe("SettingsPage", () => {
  it("hiện hồ sơ người dùng từ /auth/me", async () => {
    renderWithClient();
    expect(await screen.findByText("Lê Tài Chính")).toBeTruthy();
    expect(screen.getByText("finance.lead")).toBeTruthy();
    expect(screen.getByText("finance.lead@local")).toBeTruthy();
    expect(screen.getByText("finance.tax_lead")).toBeTruthy();
  });

  it("nạp tuỳ chọn thông báo từ server", async () => {
    renderWithClient();
    const inApp = await screen.findByLabelText("Thông báo trong ứng dụng");
    expect((inApp as HTMLInputElement).checked).toBe(true);
    expect((screen.getByLabelText("Thông báo qua email") as HTMLInputElement).checked).toBe(false);
  });

  it("đổi một kênh vẫn gửi đủ 4 boolean (teams/zalo = false)", async () => {
    renderWithClient();
    const email = await screen.findByLabelText("Thông báo qua email");
    fireEvent.click(email);
    await waitFor(() =>
      expect(meApi.setNotificationChannels).toHaveBeenCalledWith({
        in_app: true, email: true, teams: false, zalo: false,
      }));
    expect(await screen.findByText("Đã lưu tuỳ chọn thông báo.")).toBeTruthy();
  });

  it("FPT Chat là trạng thái CHỈ ĐỌC, có nói rõ chưa cấu hình", async () => {
    renderWithClient();
    expect(await screen.findByText("FPT Chat (kênh của tổ chức)")).toBeTruthy();
    expect(screen.getByText(/Đang bật · chưa cấu hình/)).toBeTruthy();
    // Không có ô chọn nào cho FPT Chat — chỉ 2 kênh cá nhân.
    expect(screen.getAllByRole("checkbox")).toHaveLength(2);
  });

  it("lưu thất bại (503) hiện lỗi, không im lặng", async () => {
    vi.mocked(meApi.setNotificationChannels).mockRejectedValue(
      new ApiError(503, "Service Unavailable", JSON.stringify({ message: "Kho tuỳ chọn không khả dụng." })),
    );
    renderWithClient();
    fireEvent.click(await screen.findByLabelText("Thông báo qua email"));
    expect(await screen.findByText("Kho tuỳ chọn không khả dụng.")).toBeTruthy();
  });

  it("đổi ngôn ngữ lưu vào localStorage và nhắc tải lại trang", async () => {
    renderWithClient();
    const select = await screen.findByLabelText("Ngôn ngữ nội dung");
    fireEvent.change(select, { target: { value: "en" } });
    expect(localStorage.getItem(LOCALE_KEY)).toBe("en");
    expect(screen.getByText(/tải lại trang/)).toBeTruthy();
  });

  it("bảo mật: dẫn tới trang tài khoản thật của Keycloak, không bày công tắc MFA giả", async () => {
    renderWithClient();
    const link = await screen.findByRole("link", { name: /Mở trang quản lý tài khoản/ });
    expect(link.getAttribute("href")).toBe("https://keycloak.example.test/realms/agentos/account");
    expect(link.getAttribute("rel")).toBe("noopener noreferrer");
    expect(screen.queryByLabelText(/Xác thực hai bước/)).toBeNull();
  });

  it("chế độ định danh nội bộ (không có account_url) nói thật là không khả dụng", async () => {
    vi.mocked(meApi.getIdentity).mockResolvedValue({ provider: "dev", account_url: null });
    renderWithClient();
    expect(await screen.findByText(/không có trang tự quản tài khoản/)).toBeTruthy();
    expect(screen.queryByRole("link", { name: /Mở trang quản lý tài khoản/ })).toBeNull();
  });

  it("không có quyền quản trị ⇒ không hiện khối lối tắt quản trị", async () => {
    const cap = await import("@/lib/useCapability");
    vi.spyOn(cap, "useCapabilitySet").mockReturnValue({ can: () => false, resolved: true, loading: false });
    renderWithClient();
    await screen.findByText("Lê Tài Chính");
    expect(screen.queryByText("Quản trị hệ thống")).toBeNull();
    vi.mocked(cap.useCapabilitySet).mockRestore();
  });

  it("có quyền ⇒ hiện lối tắt tới đúng khu vực được phép", async () => {
    const cap = await import("@/lib/useCapability");
    vi.spyOn(cap, "useCapabilitySet").mockReturnValue({
      can: (p: string) => p === "tenants.admin", resolved: true, loading: false,
    });
    renderWithClient();
    expect(await screen.findByText("Quản trị hệ thống")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Chuỗi (tenant)" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Người dùng" })).toBeNull();
    vi.mocked(cap.useCapabilitySet).mockRestore();
  });
});
