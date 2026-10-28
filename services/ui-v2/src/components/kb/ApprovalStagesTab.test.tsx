/**
 * Sub-tab Cấu hình → "Chuỗi duyệt" (spec kb-doc-faq-lifecycle v2 R-27): chuỗi cố định 2 cấp,
 * chỉ nhãn hiển thị theo phòng ban sửa được (khoá `role_label_*`, chỉ `kb.config`). Không còn
 * biểu mẫu thêm bước, bộ chọn "tách người duyệt", nút lưu trữ (server: 409 `CHAIN_FIXED`).
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApprovalStagesTab } from "@/components/kb/ApprovalStagesTab";
import { resolveRoleLabel } from "@/components/kb/ApprovalStagesLabels";
import { kbFaqApi } from "@/lib/kbFaqApi";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import { kbApi } from "@/lib/kbApi";
import { ApiError } from "@/lib/http";
import type { KbApprovalStageRow } from "@/lib/kbFaqTypes";
import type { KbLifecycleSetting } from "@/lib/kbLifecycleTypes";

vi.mock("@/lib/kbFaqApi", async (orig) => {
  const actual = await orig<typeof import("@/lib/kbFaqApi")>();
  return { ...actual, kbFaqApi: { ...actual.kbFaqApi, listApprovalStages: vi.fn(), patchApprovalStage: vi.fn(), createApprovalStage: vi.fn() } };
});
vi.mock("@/lib/kbLifecycleApi", async (orig) => {
  const actual = await orig<typeof import("@/lib/kbLifecycleApi")>();
  return { ...actual, kbLifecycleApi: { ...actual.kbLifecycleApi, listLifecycleSettings: vi.fn(), putLifecycleSetting: vi.fn() } };
});
vi.mock("@/lib/kbApi", async (orig) => {
  const actual = await orig<typeof import("@/lib/kbApi")>();
  return { ...actual, kbApi: { ...actual.kbApi, listCategories: vi.fn() } };
});
const caps = vi.hoisted(() => ({ granted: new Set<string>(["kb.admin", "kb.config"]) }));
vi.mock("@/lib/useCapability", () => ({
  useCapabilitySet: () => ({ can: (k: string) => caps.granted.has(k), resolved: true, loading: false }),
  useCapability: (k: string) => ({ allowed: caps.granted.has(k), resolved: true, loading: false }),
}));

const stage = (over: Partial<KbApprovalStageRow> = {}): KbApprovalStageRow => ({
  id: 7, shared: false, category_id: null, category_slug: null, category_label: null,
  stage_key: "author-review", label: "Nhân viên soạn", role: "kb.author",
  granularity: "per_question", can_edit: true, ord: 10, status: "active", sod_mode: "off", ...over,
});
const setting = (over: Partial<KbLifecycleSetting>): KbLifecycleSetting => ({
  id: 1, shared: true, department_slug: null, key: "role_label_author", value: "Nhân viên soạn", ...over,
});
const SETTINGS: KbLifecycleSetting[] = [
  setting({ id: 1 }),
  setting({ id: 2, key: "role_label_lead", value: "Trưởng bộ phận" }),
  setting({ id: 3, shared: false, department_slug: "human-resources", value: "NV" }),
  setting({ id: 4, shared: false, department_slug: "human-resources", key: "role_label_lead", value: "HR Lead" }),
];

function renderTab() {
  vi.mocked(kbFaqApi.listApprovalStages).mockResolvedValue({
    stages: [stage(), stage({ id: 9, stage_key: "director-release", label: "GĐ phát hành", role: "hr.approver", ord: 30, status: "archived" })],
    total: 2, warnings: [], granularities: [], statuses: [], sod_modes: ["off"],
  });
  vi.mocked(kbLifecycleApi.listLifecycleSettings).mockResolvedValue({
    settings: SETTINGS, total: SETTINGS.length, keys: [], tenant_wide_keys: [],
  });
  vi.mocked(kbApi.listCategories).mockResolvedValue({
    categories: [{ id: 1, shared: false, slug: "payroll", label: "Lương", ord: 0, status: "active", owner_department_slug: "human-resources" } as never],
    count: 1, statuses: [],
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><ApprovalStagesTab /></QueryClientProvider>);
}

beforeEach(() => {
  vi.clearAllMocks();
  caps.granted = new Set(["kb.admin", "kb.config"]);
});

describe("resolveRoleLabel — phòng ban → cả đơn vị → dùng chung → mặc định", () => {
  it("phòng có nhãn riêng dùng nhãn riêng; phòng khác giữ mặc định", () => {
    expect(resolveRoleLabel(SETTINGS, "role_label_author", "human-resources", "x")).toBe("NV");
    expect(resolveRoleLabel(SETTINGS, "role_label_author", "finance", "x")).toBe("Nhân viên soạn");
    expect(resolveRoleLabel([], "role_label_lead", "", "Trưởng bộ phận")).toBe("Trưởng bộ phận");
  });
});

describe("v2 R-27 — chuỗi cố định 2 cấp, chỉ nhãn sửa được", () => {
  it("không còn biểu mẫu thêm bước / bộ chọn tách người / nút lưu trữ; bước cũ chỉ xem", async () => {
    renderTab();
    await screen.findByText("GĐ phát hành");

    expect(screen.queryByRole("button", { name: /Lưu bước duyệt/ })).toBeNull();
    expect(screen.queryByLabelText(/Quy tắc tách người duyệt/)).toBeNull();
    expect(screen.queryByRole("button", { name: /Lưu trữ bước/ })).toBeNull();
    expect(screen.getByText(/Chuỗi duyệt cố định 2 cấp/)).toBeTruthy();
    const fixed = screen.getByRole("table", { name: /Hai cấp duyệt cố định/ });
    expect(within(fixed).getByText("kb.author")).toBeTruthy();
    expect(within(fixed).getByText("kb.lead")).toBeTruthy();
  });

  it("chọn phòng HR ⇒ hiện nhãn HR; sửa nhãn Cấp 2 ⇒ PUT đúng khoá + phòng ban, báo cũ → mới", async () => {
    vi.mocked(kbLifecycleApi.putLifecycleSetting).mockResolvedValue({
      ...setting({ id: 4, shared: false, department_slug: "human-resources", key: "role_label_lead", value: "Trưởng phòng NS" }),
      previous_value: "HR Lead",
    });
    renderTab();
    const dept = await screen.findByLabelText("Phòng ban");
    await screen.findByRole("option", { name: "human-resources" });
    fireEvent.change(dept, { target: { value: "human-resources" } });

    await waitFor(() => expect((screen.getByLabelText("Nhãn Cấp 1") as HTMLInputElement).value).toBe("NV"));
    fireEvent.change(screen.getByLabelText("Nhãn Cấp 2"), { target: { value: "Trưởng phòng NS" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu nhãn" }));

    await waitFor(() => expect(kbLifecycleApi.putLifecycleSetting).toHaveBeenCalledWith(
      "role_label_lead", { value: "Trưởng phòng NS", department_slug: "human-resources" }));
    expect(kbLifecycleApi.putLifecycleSetting).toHaveBeenCalledTimes(1);
    expect(await screen.findByText(/“HR Lead” → “Trưởng phòng NS”/)).toBeTruthy();
  });

  it("nhãn rỗng ⇒ lỗi, không gọi API", async () => {
    renderTab();
    await screen.findByText("GĐ phát hành");
    fireEvent.change(screen.getByLabelText("Nhãn Cấp 1"), { target: { value: "  " } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu nhãn" }));

    expect(await screen.findByText(/Nhãn Cấp 1 không được để trống/)).toBeTruthy();
    expect(kbLifecycleApi.putLifecycleSetting).not.toHaveBeenCalled();
  });

  it("server từ chối (403 thiếu kb.config) ⇒ câu nêu đúng quyền", async () => {
    vi.mocked(kbLifecycleApi.putLifecycleSetting).mockRejectedValue(
      new ApiError(403, "Forbidden", JSON.stringify({ code: "PERMISSION_DENIED", permission: "kb.config" })));
    renderTab();
    await screen.findByText("GĐ phát hành");
    fireEvent.change(screen.getByLabelText("Nhãn Cấp 1"), { target: { value: "Soạn thảo" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu nhãn" }));

    expect(await screen.findByText(/kb\.config/, { selector: "[role=alert]" })).toBeTruthy();
  });

  it("R-48: không có kb.config ⇒ ghi chú chỉ đọc; ô nhãn + nút “Lưu nhãn” HIỆN nhưng KHOÁ, không gọi API", async () => {
    caps.granted = new Set(["kb.admin"]);
    renderTab();
    await screen.findByText("GĐ phát hành");

    expect(screen.getByTestId("kb-config-read-only")).toBeTruthy();
    for (const l of ["Nhãn Cấp 1", "Nhãn Cấp 2"]) {
      expect((screen.getByLabelText(l) as HTMLInputElement).disabled).toBe(true);
    }
    const save = screen.getByRole("button", { name: "Lưu nhãn" });
    expect((save as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Nhãn Cấp 1"), { target: { value: "Đổi lén" } });
    fireEvent.click(save);
    await new Promise((r) => setTimeout(r, 0));
    expect(kbLifecycleApi.putLifecycleSetting).not.toHaveBeenCalled();
  });
});
