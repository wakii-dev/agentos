/**
 * Test khối "Ảnh OCR chứng từ" (Cấu hình nền tảng, factory S2b): đọc số ngày giữ ảnh của chuỗi,
 * lưu số ngày theo đúng chuỗi + khoá, chặn sớm số ngoài khoảng, nêu lỗi backend.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApiError } from "@/lib/http";
import { adminApi, type TenantMeta } from "@/lib/adminApi";
import type { KbSetting } from "@/lib/adminKbSettingsApi";
import { workflowOcrSettingsApi } from "@/lib/adminWorkflowOcrSettingsApi";
import { WorkflowOcrSettingsPanel } from "@/components/admin/WorkflowOcrSettingsPanel";

vi.mock("@/lib/adminApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/adminApi")>();
  return { ...actual, adminApi: { adminListTenants: vi.fn() } };
});
vi.mock("@/lib/adminWorkflowOcrSettingsApi", () => ({
  workflowOcrSettingsApi: { get: vi.fn(), set: vi.fn() },
}));

const TENANTS: TenantMeta[] = [
  { slug: "long_chau", display_name: "AgentOS", sub_label: "FRT · Long Châu", logo: "LC", brand_color: "", timezone: "Asia/Ho_Chi_Minh", status: "active", parent_slug: null },
];
const RETENTION: KbSetting = {
  key: "workflow.ocr.retention_days", env_key: "", group: "workflow_ocr", kind: "int", value: 30,
  source: "default", seed_value: 30, seed_source: "default", read_only: false, minimum: 1,
  maximum: 365, min_exclusive: false, choices: [], max_len: null, unit: "ngày", stored_raw: null,
  error: null,
};
const VIEW = { tenant_id: "long_chau", settings: [RETENTION] };
const LABEL = "Số ngày giữ ảnh trang chứng từ đã OCR";

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter><WorkflowOcrSettingsPanel /></MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(adminApi.adminListTenants).mockResolvedValue(TENANTS);
  vi.mocked(workflowOcrSettingsApi.get).mockResolvedValue(VIEW);
  vi.mocked(workflowOcrSettingsApi.set).mockResolvedValue(VIEW);
});

describe("WorkflowOcrSettingsPanel", () => {
  it("loads the retention of the selected tenant", async () => {
    renderPanel();
    expect(await screen.findByLabelText(LABEL)).toHaveProperty("value", "30");
    expect(workflowOcrSettingsApi.get).toHaveBeenCalledWith("long_chau");
  });

  it("saves the retention as a number", async () => {
    renderPanel();
    fireEvent.change(await screen.findByLabelText(LABEL), { target: { value: "14" } });
    fireEvent.click(screen.getByRole("button", { name: `Lưu ${LABEL}` }));
    await waitFor(() => expect(workflowOcrSettingsApi.set).toHaveBeenCalledWith(
      "long_chau", "workflow.ocr.retention_days", 14));
    expect(await screen.findByText(/Đã lưu “Số ngày giữ ảnh/)).toBeTruthy();
  });

  it("blocks a retention above the maximum before calling the server", async () => {
    renderPanel();
    fireEvent.change(await screen.findByLabelText(LABEL), { target: { value: "400" } });
    expect(await screen.findByRole("alert")).toHaveProperty("textContent", "Phải ≤ 365.");
    expect(workflowOcrSettingsApi.set).not.toHaveBeenCalled();
  });

  it("names a refused save instead of failing silently", async () => {
    vi.mocked(workflowOcrSettingsApi.set).mockRejectedValue(new ApiError(422, "Unprocessable Entity",
      JSON.stringify({ detail: "Giá trị không hợp lệ: must be ≥ 1." })));
    renderPanel();
    fireEvent.change(await screen.findByLabelText(LABEL), { target: { value: "7" } });
    fireEvent.click(screen.getByRole("button", { name: `Lưu ${LABEL}` }));
    expect(await screen.findByText(/Giá trị không hợp lệ/)).toBeTruthy();
  });

  it("shows and saves the per-category retention of workflow files (GOV2)", async () => {
    const personal: KbSetting = { ...RETENTION, key: "workflow.artifacts.retention_days.personal",
      group: "workflow_artifacts", value: 90, seed_value: 90, maximum: 3650 };
    vi.mocked(workflowOcrSettingsApi.get).mockResolvedValue({ ...VIEW, settings: [RETENTION, personal] });
    renderPanel();
    const label = "Số ngày giữ tệp — dữ liệu cá nhân";
    fireEvent.change(await screen.findByLabelText(label), { target: { value: "60" } });
    fireEvent.click(screen.getByRole("button", { name: `Lưu ${label}` }));
    await waitFor(() => expect(workflowOcrSettingsApi.set).toHaveBeenCalledWith(
      "long_chau", "workflow.artifacts.retention_days.personal", 60));
  });
});
