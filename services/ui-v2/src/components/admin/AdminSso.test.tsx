/**
 * Test panel "Đăng nhập SSO" (spec v3-sso-login R-8) trên `/admin/settings`.
 *
 * Soi đúng thứ admin cần: thấy cả IdP bật lẫn tắt, biết đang dùng seed env,
 * thêm/sửa/tắt đi đúng route admin, và lỗi của server (alias không có trên
 * realm 422, Keycloak không phản hồi 503) hiện ra thay vì nuốt.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApiError } from "@/lib/http";
import { ssoApi, type SsoProvider } from "@/lib/ssoApi";
import { SsoProvidersPanel } from "@/components/admin/SsoProvidersPanel";

vi.mock("@/lib/ssoApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/ssoApi")>();
  return {
    ...actual,
    ssoApi: { listProviders: vi.fn(), createProvider: vi.fn(), updateProvider: vi.fn(), publicProviders: vi.fn() },
  };
});

const ROWS: SsoProvider[] = [
  { alias: "frt-identity", label: "FPTShop", enabled: true, order: 0, updated_by: null, updated_at: null },
  { alias: "frt-identity-lc", label: "Long Châu", enabled: false, order: 1, updated_by: null, updated_at: null },
];

function problem(status: number, code: string, detail: string, field?: string): ApiError {
  return new ApiError(status, "ERR", JSON.stringify({
    code, detail, location: { scope: "admin_sso", ...(field ? { field } : {}) },
  }));
}

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter><SsoProvidersPanel /></MemoryRouter>
    </QueryClientProvider>,
  );
}

function fillCreate(alias: string, label: string) {
  fireEvent.change(screen.getByLabelText("Alias trên realm"), { target: { value: alias } });
  fireEvent.change(screen.getByLabelText("Nhãn trên nút"), { target: { value: label } });
  fireEvent.click(screen.getByRole("button", { name: "Thêm nhà cung cấp" }));
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(ssoApi.listProviders).mockResolvedValue({ providers: ROWS, source: "env" });
  vi.mocked(ssoApi.updateProvider).mockImplementation(async (alias, body) => ({
    ...(ROWS.find((r) => r.alias === alias) as SsoProvider), ...body,
  }));
});

describe("SsoProvidersPanel", () => {
  it("liệt kê cả IdP bật lẫn tắt và báo đang dùng seed env", async () => {
    renderPanel();
    expect(await screen.findByText("frt-identity")).toBeTruthy();
    expect(screen.getByText("frt-identity-lc")).toBeTruthy();
    expect(screen.getByText("Đang hiện")).toBeTruthy();
    expect(screen.getByText("Đã tắt")).toBeTruthy();
    expect(screen.getByText(/đang dùng giá trị môi trường/)).toBeTruthy();
  });

  it("source=db ⇒ không còn ghi chú seed env", async () => {
    vi.mocked(ssoApi.listProviders).mockResolvedValue({ providers: ROWS, source: "db" });
    renderPanel();
    await screen.findByText("frt-identity");
    expect(screen.queryByText(/đang dùng giá trị môi trường/)).toBeNull();
  });

  it("tắt một IdP ⇒ PATCH {enabled:false} (soft-delete, không có xoá)", async () => {
    renderPanel();
    await screen.findByText("frt-identity");
    fireEvent.click(screen.getByLabelText("Bật", { selector: "#sso-frt-identity-enabled" }));
    await waitFor(() => expect(ssoApi.updateProvider).toHaveBeenCalledWith("frt-identity", { enabled: false }));
  });

  it("sửa nhãn + thứ tự ⇒ PATCH chỉ các trường đã đổi", async () => {
    renderPanel();
    await screen.findByText("frt-identity");
    fireEvent.change(screen.getByLabelText("Nhãn của frt-identity"), { target: { value: "FPT Shop" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu frt-identity" }));
    await waitFor(() => expect(ssoApi.updateProvider).toHaveBeenCalledWith("frt-identity", { label: "FPT Shop" }));

    fireEvent.change(screen.getByLabelText("Thứ tự của frt-identity-lc"), { target: { value: "5" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu frt-identity-lc" }));
    await waitFor(() => expect(ssoApi.updateProvider).toHaveBeenCalledWith("frt-identity-lc", { order: 5 }));
  });

  it("nút Lưu khoá khi chưa đổi gì", async () => {
    renderPanel();
    await screen.findByText("frt-identity");
    expect(screen.getByRole("button", { name: "Lưu frt-identity" }).hasAttribute("disabled")).toBe(true);
  });

  it("thứ tự không nguyên (1.5) ⇒ nút Lưu khoá (schema order: integer)", async () => {
    renderPanel();
    await screen.findByText("frt-identity");
    fireEvent.change(screen.getByLabelText("Thứ tự của frt-identity"), { target: { value: "1.5" } });
    expect(screen.getByRole("button", { name: "Lưu frt-identity" }).hasAttribute("disabled")).toBe(true);
  });

  it("thêm IdP ⇒ POST alias + label + enabled", async () => {
    vi.mocked(ssoApi.createProvider).mockResolvedValue(
      { alias: "frt-new", label: "Mới", enabled: true, order: 2, updated_by: "admin", updated_at: "2026-10-21T00:00:00Z" });
    renderPanel();
    await screen.findByText("frt-identity");
    fillCreate("frt-new", "Mới");
    await waitFor(() =>
      expect(ssoApi.createProvider).toHaveBeenCalledWith({ alias: "frt-new", label: "Mới", enabled: true }));
    expect(await screen.findByText(/Đã thêm “Mới” \(frt-new\)/)).toBeTruthy();
  });

  it("422 field=alias (không có trên realm) ⇒ lỗi gắn vào ô alias", async () => {
    vi.mocked(ssoApi.createProvider).mockRejectedValue(
      problem(422, "VALIDATION_ERROR", "Realm Keycloak không có identity provider 'nope'.", "alias"));
    renderPanel();
    await screen.findByText("frt-identity");
    fillCreate("nope", "Nope");
    expect(await screen.findByText(/không có identity provider 'nope'/)).toBeTruthy();
    expect(screen.getByLabelText("Alias trên realm").getAttribute("aria-invalid")).toBe("true");
  });

  it("503 Keycloak không phản hồi ⇒ hiện lời của server, ô alias không bị đánh lỗi", async () => {
    vi.mocked(ssoApi.createProvider).mockRejectedValue(
      problem(503, "KEYCLOAK_UNAVAILABLE", "Không kiểm tra được alias vì Keycloak không phản hồi."));
    renderPanel();
    await screen.findByText("frt-identity");
    fillCreate("frt-x", "X");
    expect(await screen.findByText(/Keycloak không phản hồi/)).toBeTruthy();
    expect(screen.getByLabelText("Alias trên realm").getAttribute("aria-invalid")).toBeNull();
  });

  it("bật lại IdP mà realm không còn alias ⇒ hiện lỗi 422 của server", async () => {
    vi.mocked(ssoApi.updateProvider).mockRejectedValue(
      problem(422, "VALIDATION_ERROR", "Realm Keycloak không có identity provider 'frt-identity-lc'.", "alias"));
    renderPanel();
    await screen.findByText("frt-identity-lc");
    fireEvent.click(screen.getByLabelText("Bật", { selector: "#sso-frt-identity-lc-enabled" }));
    expect(await screen.findByText(/không có identity provider 'frt-identity-lc'/)).toBeTruthy();
  });
});
