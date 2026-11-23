/**
 * Test thẻ "Tự duyệt" (spec approval-policy-admin R-1, R-5, R-7, R-8, R-9, #2290): cây nhân viên số →
 * quy trình; bấm một quy trình mở bảng bước duyệt ngay dưới nó (một quy trình mở một lúc); ô chế độ
 * theo chuỗi sửa trong bảng; dự phòng chỉ hiện với "Theo người đã duyệt quy trình cha"; Lưu gửi một
 * PUT mỗi cặp (chế độ, dự phòng); "Ghi bằng PAT của bạn" bắt buộc khi chuỗi đã đổi dùng PAT của
 * admin; lỗi 422 theo chuỗi hiện trong ô; bước khoá chỉ đọc + lý do; trạng thái tải / rỗng / lỗi;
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

const STEP = "AMS xác nhận phản hồi";
const FS = "FRT · FPT Shop";
const LC = "FRT · Long Châu";

const CATALOG: AutoApprovalCatalog = { workers: [{ worker_key: "wk_ams_w1", name: "Điều phối ticket AMS", flows: [
  { flow_key: "wf_ams_w1_04", name: "Phản hồi requester", steps: [{
    step_id: "s03_approval", title: STEP, meaning: "AMS xác nhận trên AgentOS", eligible: true,
    refusal: null, writes: [{ step_id: "s04_comment", title: "Comment kết quả", server_key: "jira-write",
      server_name: "Jira (ghi)", skill_id: "mcp_jira_write_add_comment", level: "L3" }],
    tenants: [tenant("fptshop", true, "approver"),
      { ...tenant("long_chau", false, "item"), policy: { id: 4, mode: "auto", fallback: null, status: "needs_attention",
        status_reason: "pat_missing", set_by: "admin.platform", set_at: "2026-11-18T08:00:00Z", stale: false, initiator_may_decide: false } }],
  }] },
  { flow_key: "wf_ams_w1_02", name: "Phân loại ticket", steps: [{
    step_id: "s05_approval", title: "AMS xác nhận đề xuất phân loại", meaning: "", eligible: false,
    refusal: "editable_inputs", writes: [], tenants: [tenant("long_chau", false, "item")] }] },
] }] };

const modeOf = (step: string, entity: string) => `Chế độ của bước ${step} ở chuỗi ${entity}`;
const fallbackOf = (step: string, entity: string) =>
  `Khi quy trình cha không có người duyệt, bước ${step} ở chuỗi ${entity}`;

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><AutoApprovalPanel /></QueryClientProvider>);
}

async function openFlow(name: string, firstEntity = FS) {
  renderPanel();
  fireEvent.click(await screen.findByRole("button", { name: "▸ Điều phối ticket AMS (2 quy trình)" }));
  fireEvent.click(screen.getByRole("button", { name: `Quy trình ${name}` }));
  const region = await screen.findByRole("region", { name: `Bước duyệt của quy trình ${name}` });
  await within(region).findByRole("columnheader", { name: firstEntity });
  return region;
}

const select = (region: HTMLElement, label: string) => within(region).getByLabelText(label) as HTMLSelectElement;

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(adminApi.adminListTenants).mockResolvedValue(TENANTS);
  vi.mocked(adminAutoApprovalApi.steps).mockResolvedValue(CATALOG);
  vi.mocked(adminAutoApprovalApi.setStep).mockResolvedValue(CATALOG.workers[0].flows[0].steps[0]);
});

describe("AutoApprovalPanel", () => {
  it("lists the workflows of a worker with warnings and opens one table at a time", async () => {
    renderPanel();
    fireEvent.click(await screen.findByRole("button", { name: "▸ Điều phối ticket AMS (2 quy trình)" }));
    expect(screen.getByText("Cần chú ý")).toBeTruthy();
    const first = screen.getByRole("button", { name: "Quy trình Phản hồi requester" });
    expect(first.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(first);
    expect(first.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByRole("region", { name: "Bước duyệt của quy trình Phản hồi requester" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Quy trình Phân loại ticket" }));
    expect(screen.queryByRole("region", { name: "Bước duyệt của quy trình Phản hồi requester" })).toBeNull();
    expect(screen.getByRole("region", { name: "Bước duyệt của quy trình Phân loại ticket" })).toBeTruthy();
  });

  it("shows the worker, workflow and step IDs next to their names, outside the button labels", async () => {
    renderPanel();
    const worker = await screen.findByRole("button", { name: "▸ Điều phối ticket AMS (2 quy trình)" });
    expect(screen.getByText("wk_ams_w1").tagName).toBe("CODE");
    expect(worker.textContent).not.toContain("wk_ams_w1");
    fireEvent.click(worker);
    const flow = screen.getByRole("button", { name: "Quy trình Phản hồi requester" });
    expect(screen.getByText("wf_ams_w1_04")).toBeTruthy();
    expect(screen.getByText("wf_ams_w1_02")).toBeTruthy();
    expect(flow.textContent).not.toContain("wf_ams_w1_04");
    fireEvent.click(flow);
    const region = await screen.findByRole("region", { name: "Bước duyệt của quy trình Phản hồi requester" });
    expect(within(within(region).getByRole("rowheader")).getByText("s03_approval")).toBeTruthy();
  });

  it("shows one row per step with meaning, tool / impact, writes-as and the mode per tenant", async () => {
    const region = await openFlow("Phản hồi requester");
    expect(within(region).getByRole("rowheader", { name: /AMS xác nhận phản hồi/ })).toBeTruthy();
    expect(within(region).getByText("AMS xác nhận trên AgentOS")).toBeTruthy();
    expect(within(region).getByText("Comment kết quả — Jira (ghi) · kỹ năng mcp_jira_write_add_comment · mức L3")).toBeTruthy();
    expect(within(region).getByText(/người phụ trách từng mục/)).toBeTruthy();
    expect(within(region).getByText("Dùng PAT của bạn")).toBeTruthy();
    expect(within(region).getByRole("columnheader", { name: LC })).toBeTruthy();
    expect(select(region, modeOf(STEP, FS)).value).toBe("require");
    expect(select(region, modeOf(STEP, LC)).value).toBe("auto");
    expect(within(region).getByText(/Bật bởi admin\.platform/)).toBeTruthy();
    expect(within(region).queryByRole("button", { name: `Lưu bước ${STEP}` })).toBeNull();
  });

  it("keeps a locked step read-only and names the reason", async () => {
    const region = await openFlow("Phân loại ticket", LC);
    expect(within(region).queryByRole("combobox")).toBeNull();
    expect(within(region).getByText("Luôn cần người duyệt")).toBeTruthy();
    expect(within(region).getByText("Người duyệt phải sửa nội dung trên phiếu.")).toBeTruthy();
    expect(within(region).getByText("Khoá")).toBeTruthy();
  });

  it("shows the fallback only for inherit_parent and saves the changed tenant with one PUT", async () => {
    const region = await openFlow("Phản hồi requester");
    expect(within(region).queryByLabelText(fallbackOf(STEP, LC))).toBeNull();
    fireEvent.change(select(region, modeOf(STEP, LC)), { target: { value: "inherit_parent" } });
    fireEvent.change(select(region, fallbackOf(STEP, LC)), { target: { value: "require" } });
    fireEvent.click(within(region).getByRole("button", { name: `Lưu bước ${STEP}` }));
    await waitFor(() => expect(adminAutoApprovalApi.setStep).toHaveBeenCalledTimes(1));
    expect(adminAutoApprovalApi.setStep).toHaveBeenCalledWith("wf_ams_w1_04", "s03_approval",
      { tenants: ["long_chau"], mode: "inherit_parent", fallback: "require", confirm_own_pat: false, initiator_may_decide: false });
    expect(await within(region).findByText(`Đã lưu bước ${STEP} cho: ${LC}.`)).toBeTruthy();
  });

  it("ticking 'let the requester decide' saves the flag with the unchanged mode (#2364)", async () => {
    const region = await openFlow("Phản hồi requester");
    fireEvent.click(within(region).getByLabelText(`${STEP} ở ${LC}: cho người khởi chạy tự quyết`));
    fireEvent.click(within(region).getByRole("button", { name: `Lưu bước ${STEP}` }));
    await waitFor(() => expect(adminAutoApprovalApi.setStep).toHaveBeenCalledTimes(1));
    expect(adminAutoApprovalApi.setStep).toHaveBeenCalledWith("wf_ams_w1_04", "s03_approval",
      { tenants: ["long_chau"], mode: "auto", fallback: null, confirm_own_pat: false, initiator_may_decide: true });
  });

  it("sends one PUT per distinct mode when tenants change to different modes", async () => {
    const region = await openFlow("Phản hồi requester");
    fireEvent.change(select(region, modeOf(STEP, FS)), { target: { value: "inherit_parent" } });
    fireEvent.change(select(region, modeOf(STEP, LC)), { target: { value: "require" } });
    fireEvent.click(within(region).getByRole("button", { name: `Lưu bước ${STEP}` }));
    await waitFor(() => expect(adminAutoApprovalApi.setStep).toHaveBeenCalledTimes(2));
    expect(vi.mocked(adminAutoApprovalApi.setStep).mock.calls.map((c) => c[2])).toEqual([
      { tenants: ["fptshop"], mode: "inherit_parent", fallback: "require", confirm_own_pat: false, initiator_may_decide: false },
      { tenants: ["long_chau"], mode: "require", fallback: null, confirm_own_pat: false, initiator_may_decide: false },
    ]);
  });

  it("requires the own-PAT confirmation when a changed tenant writes with the admin's PAT", async () => {
    const region = await openFlow("Phản hồi requester");
    fireEvent.change(select(region, modeOf(STEP, FS)), { target: { value: "auto" } });
    const save = within(region).getByRole("button", { name: `Lưu bước ${STEP}` }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    fireEvent.click(within(region).getByLabelText("Ghi bằng PAT của bạn"));
    expect(save.disabled).toBe(false);
    fireEvent.click(save);
    await waitFor(() => expect(adminAutoApprovalApi.setStep).toHaveBeenCalledWith("wf_ams_w1_04", "s03_approval",
      { tenants: ["fptshop"], mode: "auto", fallback: null, confirm_own_pat: true, initiator_may_decide: false }));
  });

  it("does not ask for the PAT confirmation on an item-actor tenant", async () => {
    const region = await openFlow("Phản hồi requester");
    fireEvent.change(select(region, modeOf(STEP, LC)), { target: { value: "inherit_parent" } });
    fireEvent.change(select(region, fallbackOf(STEP, LC)), { target: { value: "auto" } });
    expect(within(region).getByRole("button", { name: `Lưu bước ${STEP}` })).toBeTruthy();
    expect(within(region).queryByLabelText("Ghi bằng PAT của bạn")).toBeNull();
  });

  it("cancels the unsaved changes of the row", async () => {
    const region = await openFlow("Phản hồi requester");
    fireEvent.change(select(region, modeOf(STEP, LC)), { target: { value: "require" } });
    fireEvent.click(within(region).getByRole("button", { name: `Huỷ thay đổi của bước ${STEP}` }));
    expect(select(region, modeOf(STEP, LC)).value).toBe("auto");
    expect(within(region).queryByRole("button", { name: `Lưu bước ${STEP}` })).toBeNull();
  });

  it("saves a flagged rule again with the same mode", async () => {
    const region = await openFlow("Phản hồi requester");
    fireEvent.click(within(region).getByRole("button", { name: `Lưu lại chế độ của bước ${STEP} ở chuỗi ${LC}` }));
    fireEvent.click(within(region).getByRole("button", { name: `Lưu bước ${STEP}` }));
    await waitFor(() => expect(adminAutoApprovalApi.setStep).toHaveBeenCalledWith("wf_ams_w1_04", "s03_approval",
      { tenants: ["long_chau"], mode: "auto", fallback: null, confirm_own_pat: false, initiator_may_decide: false }));
  });

  it("shows the server's refusal and the reason in the tenant's cell", async () => {
    vi.mocked(adminAutoApprovalApi.setStep).mockRejectedValue(new ApiError(422, "Unprocessable", JSON.stringify({
      code: "VALIDATION_ERROR", detail: "Bạn chưa đứng tên được cho bước này ở một số chuỗi. Chưa có gì được lưu.",
      reason: "admin_not_eligible", tenants: { fptshop: "pat_missing" } })));
    const region = await openFlow("Phản hồi requester");
    fireEvent.change(select(region, modeOf(STEP, FS)), { target: { value: "auto" } });
    fireEvent.click(within(region).getByLabelText("Ghi bằng PAT của bạn"));
    fireEvent.click(within(region).getByRole("button", { name: `Lưu bước ${STEP}` }));
    expect((await within(region).findByRole("alert")).textContent).toContain("Bạn chưa đứng tên được cho bước này");
    const cell = select(region, modeOf(STEP, FS)).closest("td") as HTMLElement;
    expect(within(cell).getByText("Không lưu được: pat_missing")).toBeTruthy();
    expect(select(region, modeOf(STEP, FS)).value).toBe("auto");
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
