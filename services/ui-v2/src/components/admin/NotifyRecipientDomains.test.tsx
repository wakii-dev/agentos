/**
 * Test khối "Miền email được nhận thông báo" (Cấu hình nền tảng): đọc danh sách của chuỗi,
 * hiện nguồn hiệu lực, lưu TOÀN BỘ danh sách (mỗi dòng một miền) và hiện lỗi backend.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApiError } from "@/lib/http";
import { adminApi, type TenantMeta } from "@/lib/adminApi";
import { NotifyRecipientDomainsPanel } from "@/components/admin/NotifyRecipientDomainsPanel";

vi.mock("@/lib/adminApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/adminApi")>();
  return {
    ...actual,
    adminApi: {
      adminListTenants: vi.fn(), getNotifyRecipientDomains: vi.fn(), setNotifyRecipientDomains: vi.fn(),
    },
  };
});

const TENANTS: TenantMeta[] = [
  { slug: "fptshop", display_name: "AgentOS", sub_label: "FRT · FPT Shop", logo: "FS", brand_color: "", timezone: "Asia/Ho_Chi_Minh", status: "active", parent_slug: null },
];

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter><NotifyRecipientDomainsPanel /></MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(adminApi.adminListTenants).mockResolvedValue(TENANTS);
  vi.mocked(adminApi.getNotifyRecipientDomains).mockResolvedValue({
    tenant_id: "fptshop", domains: [], source: "tenant_users", effective_domains: ["corp.test"],
  });
});

describe("NotifyRecipientDomainsPanel", () => {
  it("shows the effective default domains of the tenant", async () => {
    renderPanel();
    expect((await screen.findByTestId("notify-domains-effective")).textContent).toContain(
      "miền email của người dùng trong chuỗi: corp.test");
    expect(adminApi.getNotifyRecipientDomains).toHaveBeenCalledWith("fptshop");
  });

  it("saves the whole list, one domain per line", async () => {
    vi.mocked(adminApi.setNotifyRecipientDomains).mockResolvedValue({
      tenant_id: "fptshop", domains: ["corp.test", "partner.vn"], source: "tenant",
      effective_domains: ["corp.test", "partner.vn"],
    });
    renderPanel();
    await screen.findByTestId("notify-domains-effective");
    fireEvent.change(screen.getByLabelText("Miền email (mỗi dòng một miền)"),
      { target: { value: "corp.test\npartner.vn\n" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu danh sách miền" }));
    await waitFor(() => expect(adminApi.setNotifyRecipientDomains).toHaveBeenCalledWith(
      "fptshop", ["corp.test", "partner.vn"]));
    expect(await screen.findByText(/Đã lưu miền email/)).toBeTruthy();
  });

  it("names a refused list instead of failing silently", async () => {
    vi.mocked(adminApi.setNotifyRecipientDomains).mockRejectedValue(new ApiError(422, "Unprocessable Entity",
      JSON.stringify({ detail: "Miền email không hợp lệ: bad domain." })));
    renderPanel();
    await screen.findByTestId("notify-domains-effective");
    fireEvent.change(screen.getByLabelText("Miền email (mỗi dòng một miền)"),
      { target: { value: "bad_domain" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu danh sách miền" }));
    expect(await screen.findByText(/Miền email không hợp lệ/)).toBeTruthy();
  });

  it("không lưu được khi danh sách của chuỗi chưa tải xong hoặc tải lỗi (review UI-6)", async () => {
    vi.mocked(adminApi.getNotifyRecipientDomains).mockRejectedValue(new ApiError(500, "Server Error", ""));
    renderPanel();
    await waitFor(() => expect(adminApi.getNotifyRecipientDomains).toHaveBeenCalled());
    const save = await screen.findByRole("button", { name: "Lưu danh sách miền" });
    await waitFor(() => expect(screen.getByText(/Không tải được danh sách miền/)).toBeTruthy());
    expect(save).toHaveProperty("disabled", true);
    fireEvent.click(save);
    expect(adminApi.setNotifyRecipientDomains).not.toHaveBeenCalled();
  });
});
