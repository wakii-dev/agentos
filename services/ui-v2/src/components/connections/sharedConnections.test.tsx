/**
 * X1 — nhân viên số dùng chung HO: chủ sở hữu quản kết nối của mọi bản (mỗi đơn vị một bản).
 *
 * Khoá: "Kết nối của tôi" có ô Đơn vị khi được quản > 1 đơn vị và mọi lệnh gửi đúng
 * `tenant`; "Đăng ký cùng mã cho cả đơn vị …" đăng ký thêm vào từng đơn vị khác; khối
 * kết nối của nhân viên số hiện từng đơn vị và gắn cho bản ở đơn vị khác kèm `tenant`.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { type ReactNode } from "react";
import {
  foreignTenant, mcpCredentialsApi, type McpCredential, type MyCredentials, type WorkerReadiness,
} from "@/lib/mcpCredentialsApi";
import { MyConnectionsPage } from "@/pages/MyConnections";
import { WorkerConnectionsPanel } from "./ConnectionReadiness";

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
const PAT = "pat-test-BBBB2222";
const cred = (tenant: string, id: string): McpCredential => ({
  id, tenant_id: tenant, owner_sub: "finance.lead", server_key: "jira", label: `Jira ${tenant}`,
  status: "active", expires_at: "2027-01-31T16:59:00+00:00", consent_at: "2026-10-24T00:00:00+00:00",
  consent_text_version: "v1", rotation_reminded_at: null, created_by: "finance.lead",
  created_at: "2026-10-24T00:00:00+00:00", updated_at: "2026-10-24T00:00:00+00:00",
  revoked_at: null, revoked_by: null,
});
const mine = (tenant: string, items: McpCredential[]): MyCredentials => ({
  tenant_id: tenant, tenants: ["fptshop", "long_chau"], items, max_days: 365,
  servers: [{ server_key: "jira", display_name: "Jira", enabled: true, consent: { version: "v1", text: "Tôi cho phép gọi {server}." } }],
  consent: { version: "v1", text: "Tôi cho phép gọi {server}." },
});
const worker = (id: string, tenant: string): WorkerReadiness => ({
  worker_id: id, worker_name: "An", tenant_id: tenant, ready: false,
  instances: [{ worker_id: "wk.fptshop", tenant_id: "fptshop" }, { worker_id: "wk.long_chau", tenant_id: "long_chau" }],
  servers: [{ server_key: "jira", display_name: "Jira", enabled: true }],
  workflows: [{ workflow_id: `wf.${tenant}`, workflow_name: `Tra ticket ${tenant}`, worker_id: id,
    owner_sub: "finance.lead", ready: false, usages: [] }],
});

function wrap(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
}

beforeEach(() => {
  vi.clearAllMocks();
  api.listMine.mockImplementation(async (t?: string) => (t === "long_chau"
    ? mine("long_chau", [cred("long_chau", "mcpc_lc")]) : mine("fptshop", [cred("fptshop", "mcpc_fs")])));
});

describe("foreignTenant", () => {
  it("chỉ trả đơn vị khi danh sách là của đơn vị khác", () => {
    expect(foreignTenant(mine("fptshop", []))).toBeUndefined();
    expect(foreignTenant(mine("long_chau", []))).toBe("long_chau");
    expect(foreignTenant({ tenant_id: "fptshop", tenants: [] })).toBeUndefined();
  });
});

describe("Kết nối của tôi — nhiều đơn vị", () => {
  it("chọn đơn vị rồi thu hồi gửi đúng tenant", async () => {
    api.revoke.mockResolvedValue({ status: "revoked", credential_id: "mcpc_lc", bindings_revoked: 0 });
    wrap(<MyConnectionsPage />);
    fireEvent.change(await screen.findByLabelText("Pháp nhân"), { target: { value: "long_chau" } });
    await screen.findByText("Jira long_chau");
    expect(api.listMine).toHaveBeenLastCalledWith("long_chau");
    fireEvent.click(screen.getByRole("button", { name: "Thu hồi Jira long_chau" }));
    fireEvent.click(screen.getByRole("button", { name: "Xác nhận thu hồi Jira long_chau" }));
    await waitFor(() => expect(api.revoke).toHaveBeenCalledWith("mcpc_lc", "long_chau"));
  });

  it("đăng ký cùng mã cho cả đơn vị khác", async () => {
    api.register.mockResolvedValue(cred("fptshop", "mcpc_new"));
    wrap(<MyConnectionsPage />);
    fireEvent.change(await screen.findByLabelText("Mã truy cập cá nhân (PAT)"), { target: { value: PAT } });
    fireEvent.click(screen.getByLabelText(/gọi Jira/));
    fireEvent.click(screen.getByLabelText("Đăng ký cùng mã cho cả pháp nhân long_chau"));
    fireEvent.click(screen.getByRole("button", { name: "Lưu kết nối" }));
    await screen.findByText(/cả pháp nhân long_chau/);
    expect(api.register).toHaveBeenCalledTimes(2);
    expect(api.register.mock.calls[0][0]).not.toHaveProperty("tenant");
    expect(api.register.mock.calls[1][0]).toMatchObject({ tenant: "long_chau", secret: PAT, server_key: "jira" });
  });
});

describe("kết nối của nhân viên số dùng chung", () => {
  it("hiện từng đơn vị và gắn cho bản ở đơn vị khác kèm tenant", async () => {
    api.worker.mockImplementation(async (id: string, t?: string) => worker(id, t ?? "fptshop"));
    api.bindWorkerServer.mockResolvedValue({ ...worker("wk.long_chau", "long_chau"), bound: 1 });
    wrap(<WorkerConnectionsPanel workerId="wk.fptshop" />);
    const away = await screen.findByRole("region", { name: "Pháp nhân long_chau" });
    expect(screen.getByRole("region", { name: "Pháp nhân fptshop" })).toBeTruthy();
    expect(api.worker).toHaveBeenCalledWith("wk.long_chau", "long_chau");
    await within(away).findByText("Tra ticket long_chau");
    const bulk = within(away).getByRole("button", { name: "Gắn cho mọi bước" });
    await waitFor(() => expect((bulk as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(bulk);
    await waitFor(() => expect(api.bindWorkerServer).toHaveBeenCalledWith("wk.long_chau", "jira", "mcpc_lc", "long_chau"));
    expect(api.listMine).toHaveBeenCalledWith("long_chau");
  });
});
