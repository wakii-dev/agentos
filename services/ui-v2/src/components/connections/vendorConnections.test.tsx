/**
 * "Kết nối của tôi" → khối Hãng ngoài (spec mcp-external-gateway T-8).
 *
 * Khoá: "Kết nối" cần đồng ý văn bản (gửi đúng phiên bản) rồi rời sang URL của hãng; khi
 * hãng đưa về (`?vendor_connect&outcome=pending&state`) trang hoàn tất ĐÚNG MỘT lần với
 * state đó; hãng từ chối ⇒ báo, không gọi hoàn tất; hãng không có OAuth ⇒ ô token hệ thống,
 * token bị xoá khỏi form sau khi lưu; ngắt kết nối cần bấm xác nhận; form mã cá nhân không
 * liệt kê hãng ngoài.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { type ReactNode } from "react";
import { vendorOAuthApi, type VendorConnection, type VendorConnectionList } from "@/lib/vendorOAuthApi";
import { type MyCredentials } from "@/lib/mcpCredentialsApi";
import { VendorConnectionsSection } from "./VendorConnectionsSection";
import { CredentialRegisterForm } from "./CredentialRegisterForm";

vi.mock("@/lib/vendorOAuthApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/vendorOAuthApi")>();
  return {
    ...actual,
    vendorOAuthApi: {
      list: vi.fn(), start: vi.fn(), complete: vi.fn(), staticToken: vi.fn(), disconnect: vi.fn(),
      profiles: vi.fn(), versions: vi.fn(), putProfile: vi.fn(), retire: vi.fn(), restore: vi.fn(),
    },
  };
});

const api = vi.mocked(vendorOAuthApi);
const TOKEN = "SAMPLE-system-user-token-1234";

const CONN: VendorConnection = {
  id: "mcpc_v1", tenant_id: "fptshop", owner_sub: "finance.lead", server_key: "meta-pages",
  label: "Fanpage test", credential_kind: "vendor_oauth", account_kind: "page", account_ref: "1234567890",
  scopes: ["pages_show_list"], status: "active", expires_at: "2027-10-25T00:00:00+00:00",
  refresh_expires_at: null, last_refreshed_at: null, refreshable: false,
  consent_at: "2026-10-25T00:00:00+00:00", consent_text_version: "vendor-oauth-consent-v1",
  created_by: "finance.lead", created_at: "2026-10-25T00:00:00+00:00", updated_at: "2026-10-25T00:00:00+00:00",
  revoked_at: null, revoked_by: null,
};
const LIST: VendorConnectionList = {
  tenant_id: "fptshop", tenants: ["fptshop"], max_days: 365, items: [CONN],
  vendors: [
    { server_key: "meta-pages", display_name: "Facebook Page", mode: "oauth", account_kinds: ["page"] },
    { server_key: "meta-whatsapp", display_name: "WhatsApp", mode: "static_token", account_kinds: ["waba_phone"] },
  ],
  consent: { version: "vendor-oauth-consent-v1", text: "Tôi cho phép dùng kết nối {vendor}." },
};

function wrap(node: ReactNode, url = "/my-connections") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[url]}>{node}</MemoryRouter></QueryClientProvider>);
}

beforeEach(() => {
  vi.clearAllMocks();
  api.list.mockResolvedValue(LIST);
});

describe("vendor connections", () => {
  it("connect needs consent, sends the shown version, then leaves for the vendor URL", async () => {
    const go = vi.fn();
    const real = window.location;
    Object.defineProperty(window, "location", { configurable: true, value: { ...real, assign: go } });
    api.start.mockResolvedValue({ authorize_url: "https://vendor.example.test/oauth?state=x", expires_in: 600 });
    wrap(<VendorConnectionsSection tenant="" onDone={() => {}} />);
    const button = await screen.findByRole("button", { name: "Kết nối với Facebook Page" });
    expect((button as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByLabelText("Tôi cho phép dùng kết nối Facebook Page."));
    fireEvent.click(button);
    await waitFor(() => expect(api.start).toHaveBeenCalledWith("meta-pages", {
      consent_text_version: "vendor-oauth-consent-v1", label: "",
    }));
    await waitFor(() => expect(go).toHaveBeenCalledWith("https://vendor.example.test/oauth?state=x"));
    Object.defineProperty(window, "location", { configurable: true, value: real });
  });

  it("completes the vendor redirect exactly once with its state", async () => {
    const state = "S".repeat(43);
    api.complete.mockResolvedValue({ server_key: "meta-pages", connected: [CONN] });
    const done = vi.fn();
    wrap(<VendorConnectionsSection tenant="" onDone={done} />,
      `/my-connections?vendor_connect=meta-pages&outcome=pending&state=${state}`);
    await waitFor(() => expect(done).toHaveBeenCalledWith("Đã kết nối 1 tài khoản của meta-pages."));
    expect(api.complete).toHaveBeenCalledTimes(1);
    expect(api.complete).toHaveBeenCalledWith("meta-pages", state);
  });

  it("a refused redirect is reported and never completed", async () => {
    wrap(<VendorConnectionsSection tenant="" onDone={() => {}} />,
      "/my-connections?vendor_connect=meta-pages&outcome=denied");
    expect(await screen.findByText(/huỷ hoặc hãng từ chối cấp quyền/)).toBeTruthy();
    expect(api.complete).not.toHaveBeenCalled();
  });

  it("a vendor without OAuth takes a system token once and clears it", async () => {
    api.staticToken.mockResolvedValue({ ...CONN, server_key: "meta-whatsapp", account_ref: "1098765" });
    wrap(<VendorConnectionsSection tenant="" onDone={() => {}} />);
    fireEvent.change(await screen.findByLabelText("Hãng"), { target: { value: "meta-whatsapp" } });
    fireEvent.change(screen.getByLabelText("Mã tài khoản của hãng"), { target: { value: "1098765" } });
    const secret = screen.getByLabelText("Token hệ thống") as HTMLInputElement;
    expect(secret.type).toBe("password");
    fireEvent.change(secret, { target: { value: TOKEN } });
    fireEvent.click(screen.getByLabelText("Tôi cho phép dùng kết nối WhatsApp."));
    fireEvent.click(screen.getByRole("button", { name: "Lưu kết nối" }));
    await waitFor(() => expect(api.staticToken).toHaveBeenCalledTimes(1));
    const [key, body] = api.staticToken.mock.calls[0];
    expect(key).toBe("meta-whatsapp");
    expect(body).toMatchObject({ account_ref: "1098765", account_kind: "waba_phone", secret: TOKEN,
      consent_text_version: "vendor-oauth-consent-v1" });
    await waitFor(() => expect(secret.value).toBe(""));
    expect(document.body.textContent).not.toContain(TOKEN);
  });

  it("disconnect needs a confirming second click", async () => {
    api.disconnect.mockResolvedValue({ status: "revoked", credential_id: "mcpc_v1", bindings_revoked: 2, vendor_revoke: "unsupported" });
    const done = vi.fn();
    wrap(<VendorConnectionsSection tenant="" onDone={done} />);
    fireEvent.click(await screen.findByRole("button", { name: "Ngắt kết nối Fanpage test" }));
    expect(api.disconnect).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Xác nhận ngắt Fanpage test" }));
    await waitFor(() => expect(api.disconnect).toHaveBeenCalledWith("mcpc_v1", undefined));
    await waitFor(() => expect(done).toHaveBeenCalledWith("Đã ngắt “Fanpage test” và gỡ khỏi 2 bước."));
  });

  it("the personal-token form never offers an external vendor", () => {
    const mine: MyCredentials = {
      tenant_id: "fptshop", tenants: ["fptshop"], items: [], max_days: 365,
      servers: [{ server_key: "jira-confluence", display_name: "Jira", enabled: true, zone: "internal",
        consent: { version: "v1", text: "{server}" } },
        { server_key: "meta-pages", display_name: "Facebook Page", enabled: true, zone: "external",
          consent: { version: "v1", text: "{server}" } }],
      consent: { version: "v1", text: "{server}" },
    };
    wrap(<CredentialRegisterForm data={mine} onDone={() => {}} />);
    const options = Array.from((screen.getByLabelText("Hệ thống") as HTMLSelectElement).options).map((o) => o.value);
    expect(options).toEqual(["jira-confluence"]);
  });
});
