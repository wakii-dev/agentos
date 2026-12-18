/**
 * Test màn "Kết nối hệ thống" (mcp-enablement R-12).
 *
 * Hành vi khoá ở đây: danh sách máy chủ + công cụ + trạng thái cổng; làm mới danh mục;
 * thêm / tắt máy chủ có lý do; chỉnh nhãn (công cụ ghi không xuống dưới L3); danh sách
 * công cụ chuỗi được dùng; trạng thái rỗng và lỗi không bao giờ im lặng. Máy chủ qua aegis
 * (mcp-aegis-inside R-8): có nhãn "Qua aegis", ô địa chỉ khoá, lỗi làm mới từng máy chủ được liệt kê.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApiError } from "@/lib/http";
import { adminApi, type TenantMeta } from "@/lib/adminApi";
import { mcpAdminApi, type McpServer, type McpServerList, type McpTool } from "@/lib/mcpAdminApi";
import { McpServersPanel } from "./McpServersPanel";

vi.mock("@/lib/adminApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/adminApi")>();
  return { ...actual, adminApi: { adminListTenants: vi.fn() } };
});
vi.mock("@/lib/mcpAdminApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/mcpAdminApi")>();
  return {
    ...actual,
    mcpAdminApi: {
      listServers: vi.fn(), createServer: vi.fn(), updateServer: vi.fn(), refresh: vi.fn(),
      setToolLabel: vi.fn(), setAllowTools: vi.fn(),
    },
  };
});

const TENANTS: TenantMeta[] = [
  { slug: "fptshop", display_name: "AgentOS", sub_label: "FRT · FPT Shop", logo: "FS", brand_color: "", timezone: "Asia/Ho_Chi_Minh", status: "active", parent_slug: "" },
];

function tool(name: string, over: Partial<McpTool> = {}): McpTool {
  return {
    name: `mcp:inside.${name}`, server_key: "inside", tool_name: name, description: `mô tả ${name}`,
    effects: "read", delegation_level: "L0", enabled: true, source: "gateway",
    label_source: "annotation", upstream_effects: "read", annotations: { readOnlyHint: true },
    override: null, last_seen_at: null, ...over,
  };
}

const SERVER: McpServer = {
  server_key: "inside", display_name: "Inside", enabled: true, source: "gateway",
  base_url: "http://agentos-mcp-gateway/mcp", timeout_s: 30, token_strategy: "user", credential_headers: [], allow_tools: null,
  tools: [
    tool("leave_balance"),
    tool("ticket_create", { effects: "write", delegation_level: "L3", label_source: "default", upstream_effects: "write", annotations: null }),
  ],
};
const RULES = { pattern: "^[A-Za-z0-9][A-Za-z0-9-]{0,63}$", reserved: ["authorization", "cookie", "host"], max: 4 };
const LIST: McpServerList = {
  tenant_id: "fptshop", gateway: { configured: true, transport: "gateway" }, credential_header_rules: RULES, servers: [SERVER],
};

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter><McpServersPanel /></MemoryRouter>
    </QueryClientProvider>,
  );
}

const REASON = "kiểm tra quy trình";

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(adminApi.adminListTenants).mockResolvedValue(TENANTS);
  vi.mocked(mcpAdminApi.listServers).mockResolvedValue(LIST);
});

describe("McpServersPanel", () => {
  it("liệt kê máy chủ, công cụ và trạng thái cổng; nhãn mặc định được đánh dấu", async () => {
    renderPanel();
    expect(await screen.findByRole("heading", { name: "Inside" })).toBeTruthy();
    expect(mcpAdminApi.listServers).toHaveBeenCalledWith("fptshop");
    expect(screen.getByText("Đã cấu hình")).toBeTruthy();
    expect(screen.getByText("leave_balance")).toBeTruthy();
    expect(screen.getByText("mcp:inside.ticket_create")).toBeTruthy();
    expect(screen.getByText(/Mặc định an toàn/)).toBeTruthy();
  });

  it("#1682: token_strategy do hệ thống đặt (runner_pat/approver_pat) hiện nhãn, KHÔNG sập cả trang", async () => {
    vi.mocked(mcpAdminApi.listServers).mockResolvedValue({
      ...LIST,
      servers: [
        { ...SERVER, server_key: "a", display_name: "Máy chủ A", token_strategy: "runner_pat" },
        { ...SERVER, server_key: "b", display_name: "Máy chủ B", token_strategy: "approver_pat" },
      ],
    });
    renderPanel();
    expect(await screen.findByRole("heading", { name: "Máy chủ A" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Máy chủ B" })).toBeTruthy();
    expect(screen.getByText(/mã truy cập cá nhân của người chạy bước/i)).toBeTruthy();
    expect(screen.getByText(/mã truy cập cá nhân của người duyệt bước/i)).toBeTruthy();
  });

  it("#1682: giá trị enum LẠ từ máy chủ (strategy/source/effects/label_source) không làm sập trang", async () => {
    vi.mocked(mcpAdminApi.listServers).mockResolvedValue({
      ...LIST,
      servers: [{
        ...SERVER,
        token_strategy: "brand_new_strategy" as never,
        source: "future_source" as never,
        tools: [tool("odd", { effects: "future_effect" as never, label_source: "future_label" as never })],
      }],
    });
    renderPanel();
    expect(await screen.findByRole("heading", { name: "Inside" })).toBeTruthy();
    expect(screen.getByText(/Brand new strategy/)).toBeTruthy();
    expect(screen.getByText("Future source")).toBeTruthy();
    expect(screen.getByText("Future effect")).toBeTruthy();
    expect(screen.getByText("Future label")).toBeTruthy();
  });

  it("#1685: giá trị enum LẠ ⇒ phần tử hiển thị có title = mã gốc (rê chuột thấy mã máy)", async () => {
    vi.mocked(mcpAdminApi.listServers).mockResolvedValue({
      ...LIST,
      servers: [{
        ...SERVER,
        token_strategy: "brand_new_strategy" as never,
        source: "future_source" as never,
        tools: [tool("odd", { effects: "future_effect" as never, label_source: "future_label" as never })],
      }],
    });
    renderPanel();
    await screen.findByRole("heading", { name: "Inside" });
    expect(screen.getByText("Future source").getAttribute("title")).toBe("future_source");
    expect(screen.getByText("Future effect").getAttribute("title")).toBe("future_effect");
    expect(screen.getByText("Future label").getAttribute("title")).toBe("future_label");
    expect(screen.getByText(/Brand new strategy/).getAttribute("title")).toBe("brand_new_strategy");
  });

  it("#1685: form sửa máy chủ với strategy do hệ thống đặt (runner_pat) giữ nguyên lựa chọn đó", async () => {
    const srv: McpServer = { ...SERVER, token_strategy: "runner_pat" };
    vi.mocked(mcpAdminApi.listServers).mockResolvedValue({ ...LIST, servers: [srv] });
    renderPanel();
    await screen.findByRole("heading", { name: "Inside" });
    fireEvent.click(screen.getByRole("button", { name: "Sửa" }));
    const form = screen.getByRole("form", { name: "Sửa máy chủ" });
    const select = within(form).getByLabelText("Cách xác thực") as HTMLSelectElement;
    expect(select.value).toBe("runner_pat");
    expect(within(select).getByRole("option", { name: /mã truy cập cá nhân của người chạy bước/i })).toBeTruthy();
  });

  it("làm mới danh mục gọi API và hiện tóm tắt", async () => {
    vi.mocked(mcpAdminApi.refresh).mockResolvedValue({
      tenant_id: "fptshop", seen: 3, upserted: ["mcp:inside.leave_balance"], disabled: ["mcp:ssc.old"], skipped: [],
      label_drift: ["mcp:ssc.ticket_create"], quarantined: [], per_server_errors: [],
    });
    renderPanel();
    await screen.findByRole("heading", { name: "Inside" });
    fireEvent.click(screen.getByRole("button", { name: "Làm mới danh mục" }));
    expect(await screen.findByText(/Cổng trả 3 công cụ/)).toBeTruthy();
    expect(mcpAdminApi.refresh).toHaveBeenCalledWith("fptshop");
    expect(screen.getByText(/mcp:ssc.old/)).toBeTruthy();
    expect(screen.getByText(/vẫn giữ nhãn GHI.*mcp:ssc.ticket_create/)).toBeTruthy();
  });

  it("chưa có máy chủ ⇒ trạng thái rỗng có hướng dẫn", async () => {
    vi.mocked(mcpAdminApi.listServers).mockResolvedValue({ ...LIST, servers: [] });
    renderPanel();
    expect(await screen.findByText("Chuỗi này chưa có máy chủ MCP nào")).toBeTruthy();
  });

  it("lỗi tải danh mục hiện thông điệp, không im lặng", async () => {
    vi.mocked(mcpAdminApi.listServers).mockRejectedValue(new ApiError(403, "Forbidden", ""));
    renderPanel();
    expect(await screen.findByText(/chưa được cấp quyền/)).toBeTruthy();
  });

  it("thêm máy chủ gửi đủ trường kèm lý do", async () => {
    vi.mocked(mcpAdminApi.createServer).mockResolvedValue({ ...SERVER, server_key: "hrm", display_name: "HRM", tools: [] });
    renderPanel();
    await screen.findByRole("heading", { name: "Inside" });
    fireEvent.click(screen.getByRole("button", { name: "+ Thêm máy chủ" }));
    const form = screen.getByRole("form", { name: "Thêm máy chủ" });
    const submit = within(form).getByRole("button", { name: "Thêm máy chủ" }) as HTMLButtonElement;
    fireEvent.change(within(form).getByLabelText("Mã máy chủ"), { target: { value: "hrm" } });
    fireEvent.change(within(form).getByLabelText("Tên hiển thị"), { target: { value: "HRM" } });
    fireEvent.change(within(form).getByLabelText(/Địa chỉ máy chủ/), { target: { value: "https://hrm.example.test/mcp" } });
    expect(submit.disabled).toBe(true); // chưa có lý do
    fireEvent.change(within(form).getByLabelText(/Lý do/), { target: { value: REASON } });
    fireEvent.click(submit);
    await waitFor(() => expect(mcpAdminApi.createServer).toHaveBeenCalledWith({
      tenant_id: "fptshop", server_key: "hrm", display_name: "HRM", base_url: "https://hrm.example.test/mcp",
      token_strategy: "user", timeout_s: 30, credential_headers: [], reason: REASON,
    }));
    expect(await screen.findByText("Đã thêm máy chủ “HRM”.")).toBeTruthy();
  });

  it("máy chủ nhận mã cá nhân phải khai header theo luật server công bố (mcp-enabler R-6)", async () => {
    vi.mocked(mcpAdminApi.createServer).mockResolvedValue({ ...SERVER, server_key: "jira", display_name: "Jira", tools: [] });
    renderPanel();
    await screen.findByRole("heading", { name: "Inside" });
    fireEvent.click(screen.getByRole("button", { name: "+ Thêm máy chủ" }));
    const form = screen.getByRole("form", { name: "Thêm máy chủ" });
    const submit = within(form).getByRole("button", { name: "Thêm máy chủ" }) as HTMLButtonElement;
    fireEvent.change(within(form).getByLabelText("Mã máy chủ"), { target: { value: "jira" } });
    fireEvent.change(within(form).getByLabelText("Tên hiển thị"), { target: { value: "Jira" } });
    fireEvent.change(within(form).getByLabelText(/Địa chỉ máy chủ/), { target: { value: "https://jira.example.test/mcp" } });
    fireEvent.change(within(form).getByLabelText(/Lý do/), { target: { value: REASON } });
    fireEvent.change(within(form).getByLabelText("Cách xác thực"), { target: { value: "skill_owner_secret" } });
    expect(submit.disabled).toBe(true); // chưa khai header
    const headers = within(form).getByLabelText("Header nhận mã truy cập");
    fireEvent.change(headers, { target: { value: "Authorization" } });
    expect(within(form).getByRole("alert").textContent).toContain("header hệ thống");
    expect(submit.disabled).toBe(true);
    fireEvent.change(headers, { target: { value: "X Bad" } });
    expect(submit.disabled).toBe(true);
    fireEvent.change(headers, { target: { value: "X-Jira-Token" } });
    expect(submit.disabled).toBe(false);
    fireEvent.click(submit);
    await waitFor(() => expect(mcpAdminApi.createServer).toHaveBeenCalledWith(expect.objectContaining({
      token_strategy: "skill_owner_secret", credential_headers: ["X-Jira-Token"],
    })));
  });

  it("tắt máy chủ phải xác nhận kèm lý do", async () => {
    vi.mocked(mcpAdminApi.updateServer).mockResolvedValue({ ...SERVER, enabled: false });
    renderPanel();
    await screen.findByRole("heading", { name: "Inside" });
    fireEvent.click(screen.getByRole("button", { name: "Tắt máy chủ" }));
    const dialog = screen.getByRole("alertdialog");
    const confirm = within(dialog).getByRole("button", { name: "Xác nhận tắt" }) as HTMLButtonElement;
    expect(confirm.disabled).toBe(true);
    fireEvent.change(within(dialog).getByLabelText(/Lý do/), { target: { value: "sự cố upstream" } });
    fireEvent.click(confirm);
    await waitFor(() => expect(mcpAdminApi.updateServer).toHaveBeenCalledWith("inside", {
      tenant_id: "fptshop", enabled: false, reason: "sự cố upstream",
    }));
  });

  it("chỉnh nhãn: công cụ ghi không chọn được dưới L3; lưu gửi override có lý do", async () => {
    vi.mocked(mcpAdminApi.setToolLabel).mockResolvedValue(tool("ticket_create", { effects: "read", delegation_level: "L0", label_source: "admin" }));
    renderPanel();
    await screen.findByRole("heading", { name: "Inside" });
    fireEvent.click(screen.getByRole("button", { name: "Chỉnh nhãn ticket_create" }));
    const form = screen.getByRole("form", { name: "Chỉnh nhãn ticket_create" });
    const level = within(form).getByLabelText(/Mức uỷ quyền/) as HTMLSelectElement;
    expect((within(level).getByRole("option", { name: "L0" }) as HTMLOptionElement).disabled).toBe(true);
    fireEvent.change(within(form).getByLabelText("Loại thao tác"), { target: { value: "read" } });
    fireEvent.change(level, { target: { value: "L0" } });
    fireEvent.change(within(form).getByLabelText(/Lý do/), { target: { value: REASON } });
    fireEvent.click(within(form).getByRole("button", { name: "Lưu nhãn" }));
    await waitFor(() => expect(mcpAdminApi.setToolLabel).toHaveBeenCalledWith("inside", "ticket_create", {
      tenant_id: "fptshop", effects: "read", delegation_level: "L0", reason: REASON,
    }));
  });

  it("thu hẹp công cụ chuỗi được dùng rồi lưu kèm lý do", async () => {
    vi.mocked(mcpAdminApi.setAllowTools).mockResolvedValue({ tenant_id: "fptshop", server_key: "inside", allow_tools: ["leave_balance"] });
    renderPanel();
    await screen.findByRole("heading", { name: "Inside" });
    const ticket = screen.getByLabelText("Cho phép ticket_create") as HTMLInputElement;
    expect(ticket.disabled).toBe(true); // không thu hẹp ⇒ mọi công cụ
    fireEvent.click(screen.getByLabelText("Chỉ các công cụ được đánh dấu bên dưới"));
    fireEvent.click(screen.getByLabelText("Cho phép ticket_create"));
    fireEvent.change(screen.getByLabelText(/Lý do/), { target: { value: REASON } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu danh sách cho phép" }));
    await waitFor(() => expect(mcpAdminApi.setAllowTools).toHaveBeenCalledWith("inside", {
      tenant_id: "fptshop", tools: ["leave_balance"], reason: REASON,
    }));
  });

  it("chỉ máy chủ qua aegis có nhãn “Qua aegis”", async () => {
    const aegis: McpServer = { ...SERVER, server_key: "lc-inside-service", display_name: "Inside (aegis)", transport: "aegis", tools: [] };
    vi.mocked(mcpAdminApi.listServers).mockResolvedValue({ ...LIST, servers: [SERVER, aegis] });
    renderPanel();
    const card = (await screen.findByRole("region", { name: "Inside (aegis)" }));
    expect(within(card).getByText("Qua aegis")).toBeTruthy();
    expect(within(screen.getByRole("region", { name: "Inside" })).queryByText("Qua aegis")).toBeNull();
  });

  it("sửa máy chủ aegis: ô địa chỉ khoá và không gửi base_url", async () => {
    const aegis: McpServer = { ...SERVER, server_key: "lc-inside-service", display_name: "Inside (aegis)", transport: "aegis", tools: [] };
    vi.mocked(mcpAdminApi.listServers).mockResolvedValue({ ...LIST, servers: [aegis] });
    vi.mocked(mcpAdminApi.updateServer).mockResolvedValue({ ...aegis, display_name: "Inside LC" });
    renderPanel();
    await screen.findByRole("heading", { name: "Inside (aegis)" });
    fireEvent.click(screen.getByRole("button", { name: "Sửa" }));
    const form = screen.getByRole("form", { name: "Sửa máy chủ" });
    const url = within(form).getByLabelText(/Địa chỉ máy chủ/) as HTMLInputElement;
    expect(url.disabled).toBe(true);
    expect(url.getAttribute("aria-describedby")).toBeTruthy();
    expect(document.getElementById(url.getAttribute("aria-describedby")!)?.textContent).toMatch(/do aegis cấp/);
    fireEvent.change(url, { target: { value: "https://other.example.test/mcp" } }); // kể cả khi DOM bị ép đổi
    fireEvent.change(within(form).getByLabelText("Tên hiển thị"), { target: { value: "Inside LC" } });
    fireEvent.change(within(form).getByLabelText(/Lý do/), { target: { value: REASON } });
    fireEvent.click(within(form).getByRole("button", { name: "Lưu máy chủ" }));
    await waitFor(() => expect(mcpAdminApi.updateServer).toHaveBeenCalledWith("lc-inside-service", {
      tenant_id: "fptshop", display_name: "Inside LC", reason: REASON,
    }));
  });

  it("làm mới: máy chủ aegis lỗi được liệt kê, phần còn lại vẫn có tóm tắt", async () => {
    vi.mocked(mcpAdminApi.refresh).mockResolvedValue({
      tenant_id: "fptshop", seen: 2, upserted: ["mcp:inside.leave_balance"], disabled: [], skipped: [], label_drift: [], quarantined: [],
      per_server_errors: [{ server_key: "lc-inside-service", reason: "upstream", error: "aegis trả 502" }],
    });
    renderPanel();
    await screen.findByRole("heading", { name: "Inside" });
    fireEvent.click(screen.getByRole("button", { name: "Làm mới danh mục" }));
    expect(await screen.findByText(/Cổng trả 2 công cụ/)).toBeTruthy();
    expect(screen.getByText(/Không làm mới được máy chủ lc-inside-service.*aegis trả 502/)).toBeTruthy();
  });
});
