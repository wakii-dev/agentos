/**
 * Test màn "Cấu hình nền tảng" (cờ tính năng theo chuỗi).
 *
 * Hai hành vi là lý do màn này tồn tại chứ không phải một dãy công tắc:
 *   • cờ `risk="live_action"` phải **xác nhận thêm** trước khi bật (bật = tác
 *     động thật ra ngoài, không đảo ngược);
 *   • cờ `security_sensitive` phải hiện cảnh báo nới biện pháp bảo vệ PII.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApiError } from "@/lib/http";
import { adminApi, type TenantFlag, type TenantMeta } from "@/lib/adminApi";
import { TenantFlagsPanel } from "@/components/admin/TenantFlagsPanel";

vi.mock("@/lib/adminApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/adminApi")>();
  return {
    ...actual,
    adminApi: { adminListTenants: vi.fn(), listTenantFlags: vi.fn(), setTenantFlag: vi.fn() },
  };
});

const TENANTS: TenantMeta[] = [
  { slug: "fptshop", display_name: "AgentOS", sub_label: "FRT · FPT Shop", logo: "FS", brand_color: "", timezone: "Asia/Ho_Chi_Minh", status: "active", parent_slug: "frt" },
  { slug: "long_chau", display_name: "AgentOS", sub_label: "FRT · Long Châu", logo: "LC", brand_color: "", timezone: "Asia/Ho_Chi_Minh", status: "active", parent_slug: "frt" },
];

const FLAGS: TenantFlag[] = [
  {
    key: "redaction.enabled", label: "admin.flags.redaction_enabled",
    description: "Công tắc chính cho lớp che dữ liệu.", enabled: true,
    source: "default", risk: null, security_sensitive: true,
  },
  {
    key: "frtai.resubmit_live", label: "admin.flags.frtai_resubmit_live",
    description: "Nộp lại hóa đơn điện tử THẬT trên cổng thuế.", enabled: false,
    source: "env", risk: "live_action", security_sensitive: false,
  },
  {
    key: "validation.strict_output_schema", label: "admin.flags.strict_output_schema",
    description: "Ràng buộc hợp đồng dữ liệu có kiểu.", enabled: false,
    source: "tenant", risk: null, security_sensitive: false,
  },
];

function renderWithClient(node: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>{node}</MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(adminApi.adminListTenants).mockResolvedValue(TENANTS);
  vi.mocked(adminApi.listTenantFlags).mockResolvedValue(FLAGS);
  vi.mocked(adminApi.setTenantFlag).mockImplementation(async (_t, key, enabled) => ({
    ...(FLAGS.find((f) => f.key === key) as TenantFlag), enabled,
  }));
});

describe("TenantFlagsPanel", () => {
  it("nhãn tiếng Việt theo key cờ (không hiện i18n key của v2)", async () => {
    renderWithClient(<TenantFlagsPanel />);
    expect(await screen.findByLabelText("Bật che PII")).toBeTruthy();
    expect(screen.getByLabelText("FRTAI · nộp lại thật")).toBeTruthy();
    expect(screen.queryByText("admin.flags.redaction_enabled")).toBeNull();
  });

  it("cờ tự duyệt gửi biểu mẫu (R-13) hiện nhãn + mô tả tiếng Việt", async () => {
    vi.mocked(adminApi.listTenantFlags).mockResolvedValue([{
      key: "devices.standing_approval_enabled", label: "admin.flags.devices_standing_approval_enabled",
      description: "admin.flags.devices_standing_approval_enabled.desc", enabled: true,
      source: "default", risk: null, security_sensitive: false,
    }]);
    renderWithClient(<TenantFlagsPanel />);
    expect(await screen.findByLabelText("Cho phép tự duyệt gửi biểu mẫu trên máy")).toBeTruthy();
    expect(screen.getByText(/các tự duyệt đang có thôi được áp dụng/)).toBeTruthy();
    expect(screen.queryByText(/admin\.flags\.devices_standing/)).toBeNull();
  });

  it("chọn sẵn chuỗi đầu tiên và tải cờ của chuỗi đó", async () => {
    renderWithClient(<TenantFlagsPanel />);
    await screen.findByLabelText("Bật che PII");
    expect((screen.getByLabelText("Chuỗi (tenant)") as HTMLSelectElement).value).toBe("fptshop");
    expect(adminApi.listTenantFlags).toHaveBeenCalledWith("fptshop");
  });

  it("hiện nhãn nguồn + cảnh báo cho cờ nhạy cảm bảo mật và hành động thật", async () => {
    renderWithClient(<TenantFlagsPanel />);
    await screen.findByLabelText("Bật che PII");
    expect(screen.getByText("Hành động thật")).toBeTruthy();
    expect(screen.getByText("Nhạy cảm bảo mật")).toBeTruthy();
    expect(screen.getByText("Riêng tenant")).toBeTruthy();
    expect(screen.getByText("Biến môi trường")).toBeTruthy();
    expect(screen.getByText(/nới một biện pháp bảo vệ dữ liệu cá nhân/)).toBeTruthy();
  });

  it("bật cờ hành-động-thật PHẢI xác nhận thêm — chưa gọi API khi mới tích", async () => {
    renderWithClient(<TenantFlagsPanel />);
    await screen.findByLabelText("FRTAI · nộp lại thật");
    fireEvent.click(screen.getByLabelText("FRTAI · nộp lại thật"));
    expect(await screen.findByText(/Xác nhận bật “FRTAI · nộp lại thật”/)).toBeTruthy();
    expect(adminApi.setTenantFlag).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Tôi hiểu, bật cờ" }));
    await waitFor(() =>
      expect(adminApi.setTenantFlag).toHaveBeenCalledWith("fptshop", "frtai.resubmit_live", true));
  });

  it("huỷ xác nhận ⇒ không gọi API", async () => {
    renderWithClient(<TenantFlagsPanel />);
    await screen.findByLabelText("FRTAI · nộp lại thật");
    fireEvent.click(screen.getByLabelText("FRTAI · nộp lại thật"));
    fireEvent.click(await screen.findByRole("button", { name: "Huỷ" }));
    expect(screen.queryByText(/Xác nhận bật/)).toBeNull();
    expect(adminApi.setTenantFlag).not.toHaveBeenCalled();
  });

  it("TẮT một cờ hành-động-thật thì áp ngay (tắt là chiều an toàn)", async () => {
    vi.mocked(adminApi.listTenantFlags).mockResolvedValue(
      FLAGS.map((f) => (f.key === "frtai.resubmit_live" ? { ...f, enabled: true } : f)),
    );
    renderWithClient(<TenantFlagsPanel />);
    await screen.findByLabelText("FRTAI · nộp lại thật");
    fireEvent.click(screen.getByLabelText("FRTAI · nộp lại thật"));
    await waitFor(() =>
      expect(adminApi.setTenantFlag).toHaveBeenCalledWith("fptshop", "frtai.resubmit_live", false));
    expect(screen.queryByText(/Xác nhận bật/)).toBeNull();
  });

  it("cờ thường áp ngay và báo đã lưu kèm tên chuỗi", async () => {
    renderWithClient(<TenantFlagsPanel />);
    await screen.findByLabelText("Bật che PII");
    fireEvent.click(screen.getByLabelText("Bật che PII"));
    await waitFor(() =>
      expect(adminApi.setTenantFlag).toHaveBeenCalledWith("fptshop", "redaction.enabled", false));
    expect(await screen.findByText(/Đã tắt “Bật che PII” cho chuỗi fptshop/)).toBeTruthy();
  });

  it("đổi chuỗi đích tải lại cờ của chuỗi mới", async () => {
    renderWithClient(<TenantFlagsPanel />);
    await screen.findByLabelText("Bật che PII");
    fireEvent.change(screen.getByLabelText("Chuỗi (tenant)"), { target: { value: "long_chau" } });
    await waitFor(() => expect(adminApi.listTenantFlags).toHaveBeenCalledWith("long_chau"));
  });

  it("400 UNKNOWN_FLAG hiện thông điệp của backend", async () => {
    vi.mocked(adminApi.setTenantFlag).mockRejectedValue(
      new ApiError(400, "Bad Request", JSON.stringify({
        code: "UNKNOWN_FLAG", detail: "Feature flag 'redaction.enabled' không tồn tại.",
      })),
    );
    renderWithClient(<TenantFlagsPanel />);
    await screen.findByLabelText("Bật che PII");
    fireEvent.click(screen.getByLabelText("Bật che PII"));
    expect(await screen.findByText(/không tồn tại/)).toBeTruthy();
  });
});
