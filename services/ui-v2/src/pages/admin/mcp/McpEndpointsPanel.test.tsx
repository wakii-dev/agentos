/**
 * Test bảng "Địa chỉ hệ thống theo môi trường" (quyết định B 2026-10-25).
 *
 * Khoá: 3 môi trường mỗi hệ thống; dấu "dùng chung URL" và "gọi chéo"; sửa chỉ gửi trường
 * đã đổi kèm lý do; chọn dùng chung URL thì không gửi URL riêng; xác minh có lý do; thiếu
 * cấu hình môi trường thì báo lỗi rõ, không đoán.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { mcpEndpointsApi, type McpEndpointList, type McpEndpointRow } from "@/lib/mcpEndpointsApi";
import { McpEndpointsPanel } from "./McpEndpointsPanel";

vi.mock("@/lib/mcpEndpointsApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/mcpEndpointsApi")>();
  return { ...actual, mcpEndpointsApi: { list: vi.fn(), put: vi.fn(), verify: vi.fn() } };
});

function row(over: Partial<McpEndpointRow>): McpEndpointRow {
  return {
    server_key: "jira-confluence", environment: "uat", base_url: "", auth_method: "pat",
    credential_headers: [], gateway_target: "", test_account: "", rate_limit: "", notes: "",
    cross_env_of: null, zone: "internal", allowed_hosts: [],
    status: "ready", source: "admin", verified_at: null, verified_by: null,
    updated_by: "admin.platform", created_at: "2026-10-25T00:00:00Z", updated_at: "2026-10-25T00:00:00Z",
    ...over,
  };
}

const LIST: McpEndpointList = {
  environments: ["ci", "uat", "prod"], auth_methods: ["pat", "service_account"],
  zones: ["internal", "external"], statuses: ["planned", "ready", "verified"], active_environment: "ci", active_environment_error: "",
  servers: [{
    server_key: "jira-confluence",
    environments: {
      ci: row({ environment: "ci", cross_env_of: "uat", auth_method: "" }),
      uat: row({ base_url: "https://jira-uat.example.com" }),
      prod: null,
    },
    active: {
      server_key: "jira-confluence", environment: "ci", source_environment: "uat",
      base_url: "https://jira-uat.example.com", auth_method: "pat", credential_headers: [],
      gateway_target: "", status: "ready", cross_env: true,
    },
    unresolved: "",
  }],
};

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><McpEndpointsPanel /></QueryClientProvider>);
}

const REASON = "B điền checklist";

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(mcpEndpointsApi.list).mockResolvedValue(LIST);
  vi.mocked(mcpEndpointsApi.put).mockResolvedValue(row({ environment: "prod" }));
  vi.mocked(mcpEndpointsApi.verify).mockResolvedValue(row({ status: "verified" }));
});

describe("McpEndpointsPanel", () => {
  it("hiện 3 môi trường, dấu dùng chung URL và gọi chéo của môi trường đang chạy", async () => {
    renderPanel();
    expect(await screen.findByText("Dùng chung URL của UAT")).toBeTruthy();
    expect(screen.getByText("Gọi chéo sang UAT")).toBeTruthy();
    expect(screen.getByText("Chưa khai")).toBeTruthy();
    expect(screen.getAllByText("https://jira-uat.example.com").length).toBe(2);
  });

  it("sửa Production: chỉ gửi trường đã đổi + lý do; dùng chung URL thì không gửi URL", async () => {
    renderPanel();
    fireEvent.click(await screen.findByRole("button", { name: "Sửa jira-confluence ở Production" }));
    fireEvent.change(screen.getByLabelText("URL hệ thống"), { target: { value: "https://jira.example.com" } });
    fireEvent.change(screen.getByLabelText("Tài khoản thử (chỉ tên)"), { target: { value: "svc.agentos" } });
    const save = screen.getByRole("button", { name: "Lưu địa chỉ" });
    expect((save as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Lý do (ghi vào nhật ký kiểm toán)"), { target: { value: REASON } });
    fireEvent.click(save);
    await waitFor(() => expect(mcpEndpointsApi.put).toHaveBeenCalledWith("jira-confluence", "prod", {
      base_url: "https://jira.example.com", test_account: "svc.agentos", reason: REASON,
    }));
  });

  it("chọn dùng chung URL ⇒ ẩn ô URL và gửi cross_env_of", async () => {
    renderPanel();
    fireEvent.click(await screen.findByRole("button", { name: "Sửa jira-confluence ở Production" }));
    fireEvent.change(screen.getByLabelText("Dùng chung URL của môi trường khác"), { target: { value: "uat" } });
    expect(screen.queryByLabelText("URL hệ thống")).toBeNull();
    fireEvent.change(screen.getByLabelText("Lý do (ghi vào nhật ký kiểm toán)"), { target: { value: REASON } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu địa chỉ" }));
    await waitFor(() => expect(vi.mocked(mcpEndpointsApi.put).mock.calls[0][2]).toMatchObject({ cross_env_of: "uat" }));
    expect(vi.mocked(mcpEndpointsApi.put).mock.calls[0][2]).not.toHaveProperty("base_url");
  });

  it("vùng hãng ngoài: gửi zone + danh sách host (chữ thường, bỏ trùng)", async () => {
    renderPanel();
    fireEvent.click(await screen.findByRole("button", { name: "Sửa jira-confluence ở Production" }));
    expect(screen.queryByLabelText("Host hãng được phép gọi")).toBeNull();
    fireEvent.change(screen.getByLabelText("Vùng"), { target: { value: "external" } });
    fireEvent.change(screen.getByLabelText("Host hãng được phép gọi"),
      { target: { value: "Graph.Facebook.com, graph.facebook.com auth.example.com" } });
    fireEvent.change(screen.getByLabelText("Lý do (ghi vào nhật ký kiểm toán)"), { target: { value: REASON } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu địa chỉ" }));
    await waitFor(() => expect(vi.mocked(mcpEndpointsApi.put).mock.calls[0][2]).toMatchObject({
      zone: "external", allowed_hosts: ["graph.facebook.com", "auth.example.com"],
    }));
  });

  it("xác minh một môi trường đã khai, kèm lý do", async () => {
    renderPanel();
    fireEvent.click(await screen.findByRole("button", { name: "Xác minh jira-confluence ở UAT" }));
    fireEvent.change(screen.getByLabelText("Lý do (ghi vào nhật ký kiểm toán)"), { target: { value: REASON } });
    fireEvent.click(screen.getByRole("button", { name: "Xác nhận xác minh" }));
    await waitFor(() => expect(mcpEndpointsApi.verify).toHaveBeenCalledWith("jira-confluence", "uat", REASON));
  });

  it("thiếu cấu hình môi trường ⇒ báo lỗi, không đoán", async () => {
    vi.mocked(mcpEndpointsApi.list).mockResolvedValue({
      ...LIST, active_environment: null,
      active_environment_error: "AGENTOS_PLATFORM_ENVIRONMENT must be one of ('ci', 'uat', 'prod')",
      servers: LIST.servers.map((s) => ({ ...s, active: null })),
    });
    renderPanel();
    expect(await screen.findByText(/Thiếu cấu hình môi trường/)).toBeTruthy();
    expect(screen.getByText("Chưa cấu hình môi trường")).toBeTruthy();
  });
});
