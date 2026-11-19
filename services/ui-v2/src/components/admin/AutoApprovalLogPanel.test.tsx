/**
 * Test thẻ "Nhật ký tự duyệt" (spec approval-policy-admin R-10): hai tab, bộ lọc gửi đúng query,
 * "Xem thêm" truyền lại `next_cursor`, trạng thái rỗng / lỗi.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApiError } from "@/lib/http";
import { adminApi, type TenantMeta } from "@/lib/adminApi";
import { adminAutoApprovalApi } from "@/lib/adminAutoApprovalApi";
import { AutoApprovalLogPanel } from "@/components/admin/AutoApprovalLogPanel";

vi.mock("@/lib/adminApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/adminApi")>();
  return { ...actual, adminApi: { adminListTenants: vi.fn() } };
});
vi.mock("@/lib/adminAutoApprovalApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/adminAutoApprovalApi")>();
  return { ...actual, adminAutoApprovalApi: { steps: vi.fn(), setStep: vi.fn(), log: vi.fn() } };
});

const TENANTS: TenantMeta[] = [
  { slug: "long_chau", display_name: "AgentOS", sub_label: "FRT · Long Châu", logo: "LC", brand_color: "", timezone: "Asia/Ho_Chi_Minh", status: "active", parent_slug: null },
];
const CHANGE = { at: "2026-11-18T08:00:00Z", tenant_id: "long_chau", flow_key: "wf_ams_w1_04", step_id: "s03_approval",
  by: "admin.platform", event: "set" as const, mode: "inherit_parent" as const, fallback: "require" as const,
  previous_mode: null, reason: null };
const DECISION = { at: "2026-11-18T09:00:00Z", tenant_id: "long_chau", flow_key: "wf_ams_w1_04",
  workflow_id: "wf_ams_w1_04.long_chau", run_id: "run_42", step_id: "s03_approval", approval_id: "appr_1",
  on_behalf_of: "w6.approver", source: "inherit_parent" as const };

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><AutoApprovalLogPanel /></QueryClientProvider>);
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(adminApi.adminListTenants).mockResolvedValue(TENANTS);
  vi.mocked(adminAutoApprovalApi.steps).mockResolvedValue({ workers: [{ worker_key: "wk", name: "Điều phối", flows: [
    { flow_key: "wf_ams_w1_04", name: "Phản hồi requester", steps: [] }] }] });
  vi.mocked(adminAutoApprovalApi.log).mockImplementation(async (kind) => (kind === "changes"
    ? { items: [CHANGE], next_cursor: null, has_more: false }
    : { items: [DECISION], next_cursor: null, has_more: false }) as never);
});

describe("AutoApprovalLogPanel", () => {
  it("shows mode changes first, then the auto decisions tab", async () => {
    renderPanel();
    expect(await screen.findByText("Đặt chế độ")).toBeTruthy();
    expect(screen.getByText("— → Theo người đã duyệt quy trình cha")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Đã tự duyệt" }));
    expect(await screen.findByText("Kế thừa người duyệt quy trình cha")).toBeTruthy();
    expect(screen.getByText("w6.approver")).toBeTruthy();
    expect(adminAutoApprovalApi.log).toHaveBeenLastCalledWith("decisions", {}, null);
  });

  it("sends the filters as query", async () => {
    renderPanel();
    await screen.findByText("Đặt chế độ");
    await screen.findByRole("option", { name: "Phản hồi requester" });
    await screen.findByRole("option", { name: "FRT · Long Châu" });
    fireEvent.change(screen.getByLabelText("Quy trình"), { target: { value: "wf_ams_w1_04" } });
    fireEvent.change(screen.getByLabelText("Chuỗi"), { target: { value: "long_chau" } });
    fireEvent.change(screen.getByLabelText("Từ ngày"), { target: { value: "2026-11-01" } });
    fireEvent.change(screen.getByLabelText("Đến ngày"), { target: { value: "2026-11-30" } });
    await waitFor(() => expect(adminAutoApprovalApi.log).toHaveBeenLastCalledWith("changes", {
      flow_key: "wf_ams_w1_04", tenant_id: "long_chau", date_from: "2026-11-01", date_to: "2026-11-30" }, null));
  });

  it("loads the next page with the server's cursor", async () => {
    vi.mocked(adminAutoApprovalApi.log)
      .mockResolvedValueOnce({ items: [CHANGE], next_cursor: "c2", has_more: true } as never)
      .mockResolvedValueOnce({ items: [{ ...CHANGE, by: "second.admin" }], next_cursor: null, has_more: false } as never);
    renderPanel();
    fireEvent.click(await screen.findByRole("button", { name: "Xem thêm" }));
    expect(await screen.findByText("second.admin")).toBeTruthy();
    expect(adminAutoApprovalApi.log).toHaveBeenLastCalledWith("changes", {}, "c2");
    expect(screen.queryByRole("button", { name: "Xem thêm" })).toBeNull();
  });

  it("shows the empty state", async () => {
    vi.mocked(adminAutoApprovalApi.log).mockResolvedValue({ items: [], next_cursor: null, has_more: false } as never);
    renderPanel();
    expect(await screen.findByText("Không có mục nào khớp bộ lọc")).toBeTruthy();
  });

  it("shows the load error", async () => {
    vi.mocked(adminAutoApprovalApi.log).mockRejectedValue(new ApiError(500, "Server Error", "{}"));
    renderPanel();
    expect((await screen.findByRole("alert")).textContent).toBe("Không tải được nhật ký tự duyệt.");
  });
});
