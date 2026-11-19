/**
 * Test thẻ "Tự duyệt" (spec approval-policy-admin R-1, R-5, R-7, R-8, R-9): cây nhân viên số →
 * quy trình → bước dựng từ dữ liệu mẫu kiểu W1, bước khoá có lý do, chọn dự phòng chỉ hiện với
 * "Theo người đã duyệt quy trình cha", ô "Ghi bằng PAT của bạn" bắt buộc khi chuỗi đã tick dùng
 * PAT của admin, gửi đúng thân PUT, lỗi server hiện nguyên văn, trạng thái tải / rỗng / lỗi, và
 * mục nội khu nằm ngay sau "Ngưỡng duyệt" với quyền `auto_approval.admin`.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApiError } from "@/lib/http";
import { adminApi, type TenantMeta } from "@/lib/adminApi";
import { adminAutoApprovalApi, type AutoApprovalCatalog, type AutoApprovalTenant } from "@/lib/adminAutoApprovalApi";
import { AutoApprovalPanel } from "@/components/admin/AutoApprovalPanel";
import { ADMIN_SECTIONS } from "@/components/admin/AdminPage";

vi.mock("@/lib/adminApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/adminApi")>();
  return { ...actual, adminApi: { adminListTenants: vi.fn() } };
});
vi.mock("@/lib/adminAutoApprovalApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/adminAutoApprovalApi")>();
  return { ...actual, adminAutoApprovalApi: { steps: vi.fn(), setStep: vi.fn() } };
});

const TENANTS: TenantMeta[] = [
  { slug: "fptshop", display_name: "AgentOS", sub_label: "FRT · FPT Shop", logo: "FS", brand_color: "", timezone: "Asia/Ho_Chi_Minh", status: "active", parent_slug: null },
  { slug: "long_chau", display_name: "AgentOS", sub_label: "FRT · Long Châu", logo: "LC", brand_color: "", timezone: "Asia/Ho_Chi_Minh", status: "active", parent_slug: null },
];

function tenant(id: string, usesAdminPat: boolean, actor: string): AutoApprovalTenant {
  return { tenant_id: id, workflow_id: `wf_ams_w1_04.${id}`, version: "1.9.1",
    writes_as: [{ server_key: "jira-write", actor_kind: actor }], uses_admin_pat: usesAdminPat, policy: null };
}

const CATALOG: AutoApprovalCatalog = { workers: [{ worker_key: "wk_ams_w1", name: "Điều phối ticket AMS", flows: [
  { flow_key: "wf_ams_w1_04", name: "Phản hồi requester", steps: [{
    step_id: "s03_approval", title: "AMS xác nhận phản hồi", meaning: "AMS xác nhận trên AgentOS", eligible: true,
    refusal: null, writes: [{ step_id: "s04_comment", title: "Comment kết quả", server_key: "jira-write",
      server_name: "Jira (ghi)", skill_id: "mcp_jira_write_add_comment", level: "L3" }],
    tenants: [tenant("fptshop", true, "approver"),
      { ...tenant("long_chau", false, "item"), policy: { id: 4, mode: "auto", fallback: null, status: "needs_attention",
        status_reason: "pat_missing", set_by: "admin.platform", set_at: "2026-11-18T08:00:00Z", stale: false } }],
  }] },
  { flow_key: "wf_ams_w1_02", name: "Phân loại ticket", steps: [{
    step_id: "s05_approval", title: "AMS xác nhận đề xuất phân loại", meaning: "", eligible: false,
    refusal: "editable_inputs", writes: [], tenants: [tenant("long_chau", false, "item")] }] },
] }] };

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><AutoApprovalPanel /></QueryClientProvider>);
}

async function openStep(title: string) {
  renderPanel();
  fireEvent.click(await screen.findByRole("button", { name: "▸ Điều phối ticket AMS (2 quy trình)" }));
  fireEvent.click(screen.getByRole("button", { name: `Mở bước duyệt ${title}` }));
  return screen.findByRole("region", { name: `Bước duyệt ${title}` });
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(adminApi.adminListTenants).mockResolvedValue(TENANTS);
  vi.mocked(adminAutoApprovalApi.steps).mockResolvedValue(CATALOG);
});

describe("AutoApprovalPanel", () => {
  it("renders the worker → workflow → step tree with warnings and locks", async () => {
    renderPanel();
    fireEvent.click(await screen.findByRole("button", { name: "▸ Điều phối ticket AMS (2 quy trình)" }));
    expect(screen.getByText("Quy trình Phản hồi requester")).toBeTruthy();
    expect(screen.getByText("Cần chú ý")).toBeTruthy();
    expect(screen.getByText("Khoá")).toBeTruthy();
  });

  it("shows the step's meaning, the writes it opens and who they write as per tenant", async () => {
    const region = await openStep("AMS xác nhận phản hồi");
    expect(within(region).getByText("Ý nghĩa: AMS xác nhận trên AgentOS")).toBeTruthy();
    expect(within(region).getByText("Comment kết quả — Jira (ghi) · kỹ năng mcp_jira_write_add_comment · mức L3")).toBeTruthy();
    expect(within(region).getByText(/người phụ trách từng mục/)).toBeTruthy();
    expect(within(region).getByText("Dùng PAT của bạn")).toBeTruthy();
    expect(within(region).getByText(/Đặt bởi admin\.platform/)).toBeTruthy();
  });

  it("locks an ineligible step and names the reason", async () => {
    const region = await openStep("AMS xác nhận đề xuất phân loại");
    expect(within(region).getByRole("alert").textContent).toContain("người duyệt sửa được dữ liệu");
    expect((within(region).getByLabelText("Tự duyệt (thay mặt bạn)") as HTMLInputElement).disabled).toBe(true);
    expect((within(region).getByLabelText("Luôn cần người duyệt") as HTMLInputElement).disabled).toBe(false);
  });

  it("shows the fallback only for inherit_parent and sends it", async () => {
    vi.mocked(adminAutoApprovalApi.setStep).mockResolvedValue(CATALOG.workers[0].flows[0].steps[0]);
    const region = await openStep("AMS xác nhận phản hồi");
    expect(within(region).queryByLabelText("Khi quy trình cha không có người duyệt")).toBeNull();
    fireEvent.click(within(region).getByLabelText("Theo người đã duyệt quy trình cha"));
    fireEvent.change(within(region).getByLabelText("Khi quy trình cha không có người duyệt"), { target: { value: "require" } });
    fireEvent.click(within(region).getByLabelText("FRT · Long Châu"));
    fireEvent.click(within(region).getByRole("button", { name: "Lưu cho các chuỗi đã chọn" }));
    await waitFor(() => expect(adminAutoApprovalApi.setStep).toHaveBeenCalledWith("wf_ams_w1_04", "s03_approval",
      { tenants: ["long_chau"], mode: "inherit_parent", fallback: "require", confirm_own_pat: false }));
    expect(await within(region).findByText("Đã lưu chế độ cho: FRT · Long Châu.")).toBeTruthy();
  });

  it("requires the own-PAT confirmation when a ticked tenant writes with the admin's PAT", async () => {
    vi.mocked(adminAutoApprovalApi.setStep).mockResolvedValue(CATALOG.workers[0].flows[0].steps[0]);
    const region = await openStep("AMS xác nhận phản hồi");
    fireEvent.click(within(region).getByLabelText("Tự duyệt (thay mặt bạn)"));
    fireEvent.click(within(region).getByLabelText("FRT · FPT Shop"));
    const save = within(region).getByRole("button", { name: "Lưu cho các chuỗi đã chọn" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    fireEvent.click(within(region).getByLabelText("Ghi bằng PAT của bạn"));
    expect(save.disabled).toBe(false);
    fireEvent.click(save);
    await waitFor(() => expect(adminAutoApprovalApi.setStep).toHaveBeenCalledWith("wf_ams_w1_04", "s03_approval",
      { tenants: ["fptshop"], mode: "auto", fallback: null, confirm_own_pat: true }));
  });

  it("does not ask for the PAT confirmation on an item-actor tenant", async () => {
    const region = await openStep("AMS xác nhận phản hồi");
    fireEvent.click(within(region).getByLabelText("Tự duyệt (thay mặt bạn)"));
    fireEvent.click(within(region).getByLabelText("FRT · Long Châu"));
    expect(within(region).queryByLabelText("Ghi bằng PAT của bạn")).toBeNull();
  });

  it("shows the server's refusal verbatim with the reason per tenant", async () => {
    vi.mocked(adminAutoApprovalApi.setStep).mockRejectedValue(new ApiError(422, "Unprocessable", JSON.stringify({
      code: "VALIDATION_ERROR", detail: "Bạn chưa đứng tên được cho bước này ở một số chuỗi. Chưa có gì được lưu.",
      reason: "admin_not_eligible", tenants: { fptshop: "pat_missing" } })));
    const region = await openStep("AMS xác nhận phản hồi");
    fireEvent.click(within(region).getByLabelText("Tự duyệt (thay mặt bạn)"));
    fireEvent.click(within(region).getByLabelText("FRT · FPT Shop"));
    fireEvent.click(within(region).getByLabelText("Ghi bằng PAT của bạn"));
    fireEvent.click(within(region).getByRole("button", { name: "Lưu cho các chuỗi đã chọn" }));
    expect((await within(region).findByRole("alert")).textContent).toContain("Bạn chưa đứng tên được cho bước này");
    expect(within(region).getByText("FRT · FPT Shop: pat_missing")).toBeTruthy();
  });

  it("has loading, empty and error states", async () => {
    vi.mocked(adminAutoApprovalApi.steps).mockReturnValueOnce(new Promise(() => {}));
    renderPanel();
    expect(screen.getByText("Đang tải danh mục bước duyệt…")).toBeTruthy();
  });

  it("shows the empty state", async () => {
    vi.mocked(adminAutoApprovalApi.steps).mockResolvedValue({ workers: [] });
    renderPanel();
    expect(await screen.findByText("Chưa có quy trình đã phát hành nào có bước duyệt")).toBeTruthy();
  });

  it("shows the load error", async () => {
    vi.mocked(adminAutoApprovalApi.steps).mockRejectedValue(new ApiError(500, "Server Error", "{}"));
    renderPanel();
    expect((await screen.findByRole("alert")).textContent).toBe("Không tải được danh mục bước duyệt.");
  });
});

describe("ADMIN_SECTIONS", () => {
  it("puts Tự duyệt and its log right after Ngưỡng duyệt, gated by auto_approval.admin", () => {
    const at = ADMIN_SECTIONS.findIndex((s) => s.to === "/admin/policies");
    expect(ADMIN_SECTIONS.slice(at + 1, at + 3).map((s) => [s.to, s.capability])).toEqual([
      ["/admin/auto-approval", "auto_approval.admin"],
      ["/admin/auto-approval-log", "auto_approval.admin"],
    ]);
  });
});
