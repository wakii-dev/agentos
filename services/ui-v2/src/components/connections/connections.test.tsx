/**
 * "Kết nối của tôi" + tab "Kết nối" từng bước + khối kết nối của nhân viên số (mcp-enabler T-7).
 *
 * Khoá: đăng ký cần đồng ý văn bản đang hiển thị (gửi đúng phiên bản), mã bị xoá khỏi form sau
 * khi lưu; gắn một bước gửi đúng (quy trình, bước, hệ thống, kết nối); thu hồi cần bấm xác nhận;
 * gắn cho mọi bước của một hệ thống; người không phải chủ (404) không thấy gì.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { type ReactNode } from "react";
import { ApiError } from "@/lib/http";
import {
  endOfDayIso, mcpCredentialsApi, type McpCredential, type MyCredentials, type WorkflowReadiness,
} from "@/lib/mcpCredentialsApi";
import { api as portalApi } from "@/lib/api";
import { MyConnectionsPage } from "@/pages/MyConnections";
import { WorkflowConnectionsPanel } from "./WorkflowConnectionsPanel";
import { WorkerConnectionsPanel, WorkflowReadinessNote } from "./ConnectionReadiness";

vi.mock("@/lib/mcpCredentialsApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/mcpCredentialsApi")>();
  return {
    ...actual,
    mcpCredentialsApi: {
      listMine: vi.fn(), register: vi.fn(), rotate: vi.fn(), revoke: vi.fn(), workflow: vi.fn(),
      bind: vi.fn(), unbind: vi.fn(), worker: vi.fn(), bindWorkerServer: vi.fn(),
      adminList: vi.fn(), adminRevoke: vi.fn(),
    },
  };
});

const api = vi.mocked(mcpCredentialsApi);
vi.spyOn(portalApi, "getWorkflow").mockRejectedValue(new Error("không có định nghĩa"));
const PAT = "pat-test-AAAA1111";

const CRED: McpCredential = {
  id: "mcpc_1", tenant_id: "fptshop", owner_sub: "finance.lead", server_key: "jira-confluence",
  label: "Jira của tôi", status: "active", expires_at: "2027-01-31T16:59:00+00:00",
  consent_at: "2026-10-24T00:00:00+00:00", consent_text_version: "mcp-owner-consent-v1",
  rotation_reminded_at: null, created_by: "finance.lead", created_at: "2026-10-24T00:00:00+00:00",
  updated_at: "2026-10-24T00:00:00+00:00", revoked_at: null, revoked_by: null,
};
const OWNER_CONSENT = { version: "mcp-owner-consent-v1", text: "Tôi cho phép nhân viên số dùng mã để gọi {server}." };
const PERSONAL_CONSENT = {
  version: "mcp-personal-pat-consent-v1",
  text: "Tôi cho phép AgentOS dùng mã cá nhân để gọi {server} khi tôi chạy hoặc duyệt; chỉ làm điều tôi được phép trên {server}.",
};
const MINE: MyCredentials = {
  tenant_id: "fptshop", tenants: ["fptshop"], items: [CRED], max_days: 365,
  servers: [{ server_key: "jira-confluence", display_name: "Jira", enabled: true, consent: OWNER_CONSENT }],
  consent: OWNER_CONSENT,
};
const READINESS: WorkflowReadiness = {
  workflow_id: "wf_1", workflow_name: "Tra ticket", worker_id: "wk_1", owner_sub: "finance.lead",
  ready: false, candidates: [CRED],
  usages: [
    { usage_id: "s_a", server_key: "jira-confluence", server_name: "Jira", skill_id: "jira-search",
      status: "missing", message: "Kỹ năng 'jira-search' của quy trình 'Tra ticket' chưa có kết nối Jira — chủ sở hữu cần đăng ký.",
      credential_id: null, bound_at: null },
    { usage_id: "s_b", server_key: "jira-confluence", server_name: "Jira", skill_id: "jira-comment",
      status: "ready", message: null, credential_id: "mcpc_1", bound_at: "2026-10-24T00:00:00+00:00" },
  ],
};

function wrap(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
}

beforeEach(() => {
  vi.clearAllMocks();
  api.listMine.mockResolvedValue(MINE);
  api.workflow.mockResolvedValue(READINESS);
});

describe("Kết nối của tôi", () => {
  it("đăng ký cần đồng ý văn bản, gửi đúng phiên bản và xoá mã sau khi lưu", async () => {
    api.register.mockResolvedValue({ ...CRED, id: "mcpc_2", label: "" });
    wrap(<MyConnectionsPage />);
    const secret = await screen.findByLabelText("Mã truy cập cá nhân (PAT)");
    fireEvent.change(secret, { target: { value: PAT } });
    const save = screen.getByRole("button", { name: "Lưu kết nối" });
    expect((save as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByLabelText(/gọi Jira/));
    fireEvent.click(save);
    await waitFor(() => expect(api.register).toHaveBeenCalledTimes(1));
    const body = api.register.mock.calls[0][0];
    expect(body).toMatchObject({ server_key: "jira-confluence", secret: PAT, consent_text_version: "mcp-owner-consent-v1" });
    expect(body.expires_at).toMatch(/Z$/);
    await screen.findByText(/Mã truy cập không hiển thị lại/);
    expect((secret as HTMLInputElement).value).toBe("");
    expect(document.body.textContent).not.toContain(PAT);
  });

  it("TD-2089: mã cá nhân hiện và gửi văn bản ủy quyền mã cá nhân của đúng hệ thống đã chọn", async () => {
    api.listMine.mockResolvedValue({
      ...MINE,
      servers: [
        { server_key: "jira-confluence", display_name: "Jira", enabled: true, consent: OWNER_CONSENT },
        { server_key: "aegis", display_name: "Aegis", enabled: true, consent: PERSONAL_CONSENT },
      ],
    });
    api.register.mockResolvedValue({ ...CRED, id: "mcpc_3", consent_text_version: PERSONAL_CONSENT.version });
    wrap(<MyConnectionsPage />);
    fireEvent.change(await screen.findByLabelText("Hệ thống"), { target: { value: "aegis" } });
    fireEvent.change(screen.getByLabelText("Mã truy cập cá nhân (PAT)"), { target: { value: PAT } });
    const consent = screen.getByLabelText(/AgentOS dùng mã cá nhân để gọi Aegis/);
    expect(consent.closest("div")?.textContent ?? "").toContain("được phép trên Aegis");
    expect(screen.queryByLabelText(/nhân viên số dùng mã/)).toBeNull();
    fireEvent.click(consent);
    fireEvent.click(screen.getByRole("button", { name: "Lưu kết nối" }));
    await waitFor(() => expect(api.register).toHaveBeenCalledTimes(1));
    expect(api.register.mock.calls[0][0]).toMatchObject({
      server_key: "aegis", consent_text_version: "mcp-personal-pat-consent-v1" });
  });

  it("?system= (nút 'Đăng ký PAT …' của việc chờ) chọn sẵn hệ thống đó và đưa con trỏ vào ô PAT", async () => {
    api.listMine.mockResolvedValue({
      ...MINE,
      servers: [
        { server_key: "jira", display_name: "Jira", enabled: true, credential_system: "jira", consent: OWNER_CONSENT },
        { server_key: "confluence", display_name: "Confluence", enabled: true, credential_system: "confluence", consent: OWNER_CONSENT },
      ],
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={["/my-connections?system=confluence"]}><MyConnectionsPage /></MemoryRouter>
      </QueryClientProvider>,
    );
    const secret = await screen.findByLabelText("Mã truy cập cá nhân (PAT)");
    expect((screen.getByLabelText("Hệ thống") as HTMLSelectElement).value).toBe("confluence");
    await waitFor(() => expect(document.activeElement).toBe(secret));
  });

  it("không có ?system= ⇒ hệ thống đầu tiên, không cướp con trỏ", async () => {
    wrap(<MyConnectionsPage />);
    const secret = await screen.findByLabelText("Mã truy cập cá nhân (PAT)");
    expect((screen.getByLabelText("Hệ thống") as HTMLSelectElement).value).toBe("jira-confluence");
    expect(document.activeElement).not.toBe(secret);
  });

  it("ams-w1-03-monitor-pat-auto: ủy quyền comment tự động là tuỳ chọn — đánh dấu ⇒ gửi phiên bản auto", async () => {
    const AUTO_CONSENT = {
      version: "mcp-auto-comment-consent-v1",
      text: "Tôi cho phép nhân viên số dùng mã truy cập này để tự động ghi comment trên {server} đứng tên tôi cho các ticket tôi phụ trách (giám sát).",
    };
    api.listMine.mockResolvedValue({
      ...MINE,
      servers: [
        { server_key: "jira-confluence", display_name: "Jira", enabled: true, consent: OWNER_CONSENT },
        { server_key: "jira-write", display_name: "Jira (ghi)", enabled: true, consent: OWNER_CONSENT,
          auto_consent: AUTO_CONSENT },
      ],
    });
    api.register.mockResolvedValue({ ...CRED, id: "mcpc_4", consent_text_version: AUTO_CONSENT.version });
    wrap(<MyConnectionsPage />);
    fireEvent.change(await screen.findByLabelText("Hệ thống"), { target: { value: "jira-write" } });
    fireEvent.change(screen.getByLabelText("Mã truy cập cá nhân (PAT)"), { target: { value: PAT } });
    fireEvent.click(screen.getByLabelText("Tôi cho phép nhân viên số dùng mã để gọi Jira (ghi)."));
    fireEvent.click(screen.getByLabelText(/tự động ghi comment trên Jira \(ghi\) đứng tên tôi/));
    fireEvent.click(screen.getByRole("button", { name: "Lưu kết nối" }));
    await waitFor(() => expect(api.register).toHaveBeenCalledTimes(1));
    expect(api.register.mock.calls[0][0]).toMatchObject({
      server_key: "jira-write", consent_text_version: "mcp-auto-comment-consent-v1" });
  });

  it("ams-w1-03-monitor-pat-auto: không đánh dấu ủy quyền tự động ⇒ gửi văn bản bắt buộc như cũ", async () => {
    api.listMine.mockResolvedValue({
      ...MINE,
      servers: [{ server_key: "jira-write", display_name: "Jira (ghi)", enabled: true, consent: OWNER_CONSENT,
        auto_consent: { version: "mcp-auto-comment-consent-v1", text: "Tự động comment trên {server}." } }],
    });
    api.register.mockResolvedValue({ ...CRED, id: "mcpc_5" });
    wrap(<MyConnectionsPage />);
    fireEvent.change(await screen.findByLabelText("Mã truy cập cá nhân (PAT)"), { target: { value: PAT } });
    fireEvent.click(screen.getByLabelText("Tôi cho phép nhân viên số dùng mã để gọi Jira (ghi)."));
    fireEvent.click(screen.getByRole("button", { name: "Lưu kết nối" }));
    await waitFor(() => expect(api.register).toHaveBeenCalledTimes(1));
    expect(api.register.mock.calls[0][0]).toMatchObject({ consent_text_version: "mcp-owner-consent-v1" });
  });

  it("cross-tenant-person-pat R-1: tick nhiều đơn vị ⇒ MỘT yêu cầu mang tenants[], cần xác nhận", async () => {
    api.listMine.mockResolvedValue({ ...MINE, tenants_selectable: ["fptshop", "long_chau", "ho"] });
    api.register.mockResolvedValue({ ...CRED, id: "mcpc_3" });
    wrap(<MyConnectionsPage />);
    fireEvent.change(await screen.findByLabelText("Mã truy cập cá nhân (PAT)"), { target: { value: PAT } });
    fireEvent.click(screen.getByLabelText(/gọi Jira/));
    fireEvent.click(screen.getByLabelText("Tôi làm việc ở nhiều đơn vị"));
    expect(screen.queryByLabelText("fptshop")).toBeNull(); // đơn vị đang xem luôn có, không tick
    fireEvent.click(screen.getByLabelText("long_chau"));
    const save = screen.getByRole("button", { name: "Lưu kết nối" });
    expect((save as HTMLButtonElement).disabled).toBe(true); // chưa xác nhận được phép
    fireEvent.click(screen.getByLabelText(/được phép làm việc ở các đơn vị đã chọn/));
    fireEvent.click(save);
    await waitFor(() => expect(api.register).toHaveBeenCalledTimes(1));
    expect(api.register.mock.calls[0][0]).toMatchObject({ tenants: ["long_chau"] });
  });

  it("cross-tenant-person-pat: không bật nhiều đơn vị ⇒ body không có tenants", async () => {
    api.listMine.mockResolvedValue({ ...MINE, tenants_selectable: ["fptshop", "long_chau"] });
    api.register.mockResolvedValue({ ...CRED, id: "mcpc_4" });
    wrap(<MyConnectionsPage />);
    fireEvent.change(await screen.findByLabelText("Mã truy cập cá nhân (PAT)"), { target: { value: PAT } });
    fireEvent.click(screen.getByLabelText(/gọi Jira/));
    fireEvent.click(screen.getByRole("button", { name: "Lưu kết nối" }));
    await waitFor(() => expect(api.register).toHaveBeenCalledTimes(1));
    expect(api.register.mock.calls[0][0]).not.toHaveProperty("tenants");
  });

  it("cross-tenant-person-pat R-2: kết nối của nhóm hiện các đơn vị dùng chung", async () => {
    api.listMine.mockResolvedValue({ ...MINE, items: [{ ...CRED, group_id: "mcpg_1", group_tenants: ["fptshop", "long_chau"] }] });
    wrap(<MyConnectionsPage />);
    await screen.findByText("Dùng ở các đơn vị: fptshop, long_chau");
  });

  it("thu hồi cần bấm xác nhận lần hai", async () => {
    api.revoke.mockResolvedValue({ status: "revoked", credential_id: "mcpc_1", bindings_revoked: 2 });
    wrap(<MyConnectionsPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Thu hồi Jira của tôi" }));
    expect(api.revoke).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Xác nhận thu hồi Jira của tôi" }));
    await screen.findByText("Đã thu hồi “Jira của tôi” và gỡ khỏi 2 bước.");
    expect(api.revoke).toHaveBeenCalledWith("mcpc_1", undefined);
  });
});

describe("tab Kết nối của từng bước", () => {
  it("hiện câu báo đúng kỹ năng + hệ thống và gắn đúng lượt dùng", async () => {
    api.bind.mockResolvedValue({ ...READINESS, ready: true });
    wrap(<WorkflowConnectionsPanel workflowId="wf_1" />);
    expect(await screen.findByText(/Kỹ năng 'jira-search'.*chưa có kết nối Jira/)).toBeTruthy();
    expect(screen.getByText("Chưa sẵn sàng")).toBeTruthy();
    fireEvent.click(screen.getAllByRole("button", { name: "Kết nối" })[0]);
    fireEvent.click(screen.getByRole("button", { name: "Gắn kết nối" }));
    await waitFor(() => expect(api.bind).toHaveBeenCalledWith("wf_1", "s_a", "jira-confluence", "mcpc_1", undefined));
  });

  it("gỡ kết nối của bước đã gắn", async () => {
    api.unbind.mockResolvedValue(READINESS);
    wrap(<WorkflowConnectionsPanel workflowId="wf_1" />);
    await screen.findByText("✓ Đã có kết nối");
    fireEvent.click(screen.getByRole("button", { name: "Đổi kết nối" }));
    fireEvent.click(screen.getByRole("button", { name: "Gỡ kết nối" }));
    await waitFor(() => expect(api.unbind).toHaveBeenCalledWith("wf_1", "s_b", "jira-confluence", undefined));
  });

  it("#1734 — tiêu đề dòng là tên bước (không phải mã công cụ); mã chỉ ở tooltip; dòng đã gắn đề 'Đổi kết nối'", async () => {
    vi.mocked(portalApi.getWorkflow).mockResolvedValueOnce({
      id: "wf_1", name: "Tra ticket",
      steps: [{ id: "s_a", name: "Đọc ticket Jira", description: "" }, { id: "s_b", name: null, description: "" }],
    } as never);
    api.workflow.mockResolvedValue({
      ...READINESS,
      usages: READINESS.usages.map((u) => ({ ...u, skill_id: u.usage_id === "s_a" ? "mcp_jira_jira_get_issue" : "mcp_jira_jira_add_comment" })),
    });
    wrap(<WorkflowConnectionsPanel workflowId="wf_1" />);
    const named = await screen.findByText("Đọc ticket Jira");
    expect(named.getAttribute("title")).toBe("s_a · mcp_jira_jira_get_issue");
    // bước không có tên ⇒ mã công cụ đã làm đẹp, KHÔNG in `mcp_jira_jira_add_comment`
    expect(screen.getByText("Jira add comment")).toBeTruthy();
    expect(screen.queryByText(/mcp_jira_jira/)).toBeNull();
    expect(screen.getAllByRole("button", { name: "Kết nối" })).toHaveLength(1);
    expect(screen.getAllByRole("button", { name: "Đổi kết nối" })).toHaveLength(1);
  });

  it("người không phải chủ (404) không thấy gì", async () => {
    api.workflow.mockRejectedValue(new ApiError(404, "Not Found", "{}"));
    const { container } = wrap(<><WorkflowConnectionsPanel workflowId="wf_1" /><WorkflowReadinessNote workflowId="wf_1" /></>);
    await waitFor(() => expect(api.workflow).toHaveBeenCalled());
    expect(container.textContent).toBe("");
  });
});

describe("kết nối của nhân viên số", () => {
  it("gắn một kết nối cho mọi bước gọi hệ thống", async () => {
    const worker = {
      worker_id: "wk_1", worker_name: "An", tenant_id: "fptshop", instances: [], ready: false, workflows: [READINESS],
      servers: [{ server_key: "jira-confluence", display_name: "Jira", enabled: true }],
    };
    api.worker.mockResolvedValue(worker);
    api.bindWorkerServer.mockResolvedValue({ ...worker, ready: true, bound: 2 });
    wrap(<WorkerConnectionsPanel workerId="wk_1" />);
    const bulk = await screen.findByRole("button", { name: "Gắn cho mọi bước" });
    await waitFor(() => expect((bulk as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(bulk);
    await screen.findByText("Đã gắn cho 2 bước gọi Jira.");
    expect(api.bindWorkerServer).toHaveBeenCalledWith("wk_1", "jira-confluence", "mcpc_1", undefined);
  });
});

describe("endOfDayIso", () => {
  it("trả ISO có múi giờ ở cuối ngày đã chọn", () => {
    const iso = endOfDayIso("2027-01-31");
    const d = new Date(iso);
    expect(iso.endsWith("Z")).toBe(true);
    expect([d.getFullYear(), d.getMonth(), d.getDate(), d.getHours()]).toEqual([2027, 0, 31, 23]);
  });
});
