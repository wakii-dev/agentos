/**
 * Test ba danh mục quản trị (phòng ban · chuỗi · lĩnh vực) + tuân thủ của lĩnh
 * vực + gán lĩnh vực theo chuỗi.
 *
 * Trọng tâm: `PUT` chỉ gửi **trường thực sự đổi** (backend từ chối patch rỗng
 * 422 và dùng `exclude_none`), và quy ước "không có ràng buộc ⇒ được dùng mọi
 * lĩnh vực" phải nói ra trên UI chứ không để bảng trống gây hiểu sai.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApiError } from "@/lib/http";
import {
  adminApi, type Department, type DomainMeta, type NistResponse, type RedactionPolicy, type TenantMeta,
} from "@/lib/adminApi";
import { DepartmentsPanel } from "@/components/admin/DepartmentsPanel";
import { TenantsPanel } from "@/components/admin/TenantsPanel";
import { DomainsPanel } from "@/components/admin/DomainsPanel";
import { DomainGovernancePanel } from "@/components/admin/DomainGovernancePanel";
import { TenantDomainsPanel } from "@/components/admin/TenantDomainsPanel";

vi.mock("@/lib/adminApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/adminApi")>();
  return {
    ...actual,
    adminApi: {
      adminListDepartments: vi.fn(), createDepartment: vi.fn(), updateDepartment: vi.fn(),
      adminListTenants: vi.fn(), createTenant: vi.fn(), updateTenant: vi.fn(),
      adminListDomains: vi.fn(), createDomain: vi.fn(), updateDomain: vi.fn(),
      getNist: vi.fn(), updateNist: vi.fn(), listRedaction: vi.fn(), updateRedaction: vi.fn(),
      listTenantDomains: vi.fn(), setTenantDomain: vi.fn(), listRoles: vi.fn(),
    },
  };
});

const DEPARTMENTS: Department[] = [
  { slug: "tax", name: "Thuế", domain: "finance", domain_filters: [], icon: "", display_order: 10, enabled: true },
  { slug: "legal", name: "Pháp chế", domain: "legal", domain_filters: [], icon: "", display_order: 20, enabled: false },
];

const TENANTS: TenantMeta[] = [
  { slug: "fptshop", display_name: "AgentOS", sub_label: "FRT · FPT Shop", logo: "FS", brand_color: "", timezone: "Asia/Ho_Chi_Minh", status: "active", parent_slug: "frt" },
  { slug: "long_chau", display_name: "AgentOS", sub_label: "FRT · Long Châu", logo: "LC", brand_color: "", timezone: "Asia/Ho_Chi_Minh", status: "inactive", parent_slug: null },
];

const DOMAINS: DomainMeta[] = [
  { slug: "finance", name: "Tài chính", vertical: "finance", owner_role: "platform.admin", default_approver_role: "finance.approver", status: "active", template_ids: [], keywords: [] },
  { slug: "legal", name: "Pháp chế", vertical: "legal", owner_role: "platform.admin", default_approver_role: "legal.approver", status: "inactive", template_ids: [], keywords: [] },
];

const NIST: NistResponse = {
  vertical: "finance",
  profile: {
    vertical: "finance", name: "Finance baseline", mandatory_controls: ["AC-2", "AU-6"],
    delegation_max: "L3", confidence_threshold: 0.8, amount_threshold_vnd: 50000000,
    version: 2, updated_by: "khoipd", updated_at: null,
  },
  history: [],
};

const REDACTION: RedactionPolicy[] = [
  {
    domain: "finance", feature: "intake", mask_identity: true, mask_sample_values: false,
    preserve_deidentified_amounts: false, version: 1, updated_by: "seed", updated_at: null,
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
  vi.mocked(adminApi.adminListDepartments).mockResolvedValue(DEPARTMENTS);
  vi.mocked(adminApi.adminListTenants).mockResolvedValue(TENANTS);
  vi.mocked(adminApi.adminListDomains).mockResolvedValue(DOMAINS);
  vi.mocked(adminApi.listRoles).mockResolvedValue(["platform.admin", "finance.approver"]);
  vi.mocked(adminApi.getNist).mockResolvedValue(NIST);
  vi.mocked(adminApi.listRedaction).mockResolvedValue(REDACTION);
  vi.mocked(adminApi.listTenantDomains).mockResolvedValue([]);
  vi.mocked(adminApi.createDepartment).mockResolvedValue(DEPARTMENTS[0]);
  vi.mocked(adminApi.updateDepartment).mockResolvedValue(DEPARTMENTS[0]);
  vi.mocked(adminApi.createTenant).mockResolvedValue(TENANTS[0]);
  vi.mocked(adminApi.updateTenant).mockResolvedValue(TENANTS[0]);
  vi.mocked(adminApi.updateDomain).mockResolvedValue(DOMAINS[0]);
  vi.mocked(adminApi.updateNist).mockResolvedValue({ ...NIST.profile, version: 3 });
  vi.mocked(adminApi.updateRedaction).mockResolvedValue({ ...REDACTION[0], version: 2 });
  vi.mocked(adminApi.setTenantDomain).mockResolvedValue({
    tenant_id: "fptshop", domain_id: "finance", enabled: true, default_vertical: false,
  });
});

describe("DepartmentsPanel", () => {
  it("hiện phòng ban kèm lĩnh vực + trạng thái bật/tắt", async () => {
    renderWithClient(<DepartmentsPanel />);
    expect(await screen.findByText("Thuế")).toBeTruthy();
    const table = screen.getByRole("table");
    expect(table.textContent).toContain("finance");
    expect(table.textContent).toContain("Đang dùng");
    expect(table.textContent).toContain("Đã tắt");
  });

  it("sửa chỉ gửi trường đã đổi (tránh patch rỗng 422)", async () => {
    renderWithClient(<DepartmentsPanel />);
    await screen.findByText("Thuế");
    fireEvent.click(screen.getAllByRole("button", { name: "Sửa" })[0]);
    fireEvent.change(await screen.findByLabelText("Tên phòng ban tax"), { target: { value: "Thuế & Hoá đơn" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu" }));
    await waitFor(() =>
      expect(adminApi.updateDepartment).toHaveBeenCalledWith("tax", { name: "Thuế & Hoá đơn" }));
  });

  it("bấm Lưu khi chưa đổi gì ⇒ không gọi API, nói rõ lý do", async () => {
    renderWithClient(<DepartmentsPanel />);
    await screen.findByText("Thuế");
    fireEvent.click(screen.getAllByRole("button", { name: "Sửa" })[0]);
    fireEvent.click(await screen.findByRole("button", { name: "Lưu" }));
    expect(await screen.findByText("Chưa có thay đổi nào để lưu.")).toBeTruthy();
    expect(adminApi.updateDepartment).not.toHaveBeenCalled();
  });

  it("tắt một phòng ban là xoá mềm (gửi enabled=false)", async () => {
    renderWithClient(<DepartmentsPanel />);
    await screen.findByText("Thuế");
    fireEvent.click(screen.getAllByRole("button", { name: "Sửa" })[0]);
    fireEvent.click(await screen.findByLabelText("Đang dùng phòng ban tax"));
    fireEvent.click(screen.getByRole("button", { name: "Lưu" }));
    await waitFor(() => expect(adminApi.updateDepartment).toHaveBeenCalledWith("tax", { enabled: false }));
  });

  it("tạo phòng ban gửi slug + tên (lĩnh vực để trống ⇒ không gửi)", async () => {
    renderWithClient(<DepartmentsPanel />);
    await screen.findByText("Thuế");
    fireEvent.click(screen.getByRole("button", { name: "+ Thêm phòng ban" }));
    fireEvent.change(await screen.findByLabelText("Mã (slug)"), { target: { value: "ops" } });
    fireEvent.change(screen.getByLabelText("Tên phòng ban"), { target: { value: "Vận hành" } });
    fireEvent.click(screen.getByRole("button", { name: "Thêm phòng ban" }));
    await waitFor(() =>
      expect(adminApi.createDepartment).toHaveBeenCalledWith({ slug: "ops", name: "Vận hành", domain: undefined }));
  });

  it("409 trùng slug hiện thông điệp của backend", async () => {
    vi.mocked(adminApi.createDepartment).mockRejectedValue(
      new ApiError(409, "Conflict", JSON.stringify({
        code: "DEPARTMENT_EXISTS", detail: "Phòng ban 'tax' đã tồn tại.",
      })),
    );
    renderWithClient(<DepartmentsPanel />);
    await screen.findByText("Thuế");
    fireEvent.click(screen.getByRole("button", { name: "+ Thêm phòng ban" }));
    fireEvent.change(await screen.findByLabelText("Mã (slug)"), { target: { value: "tax" } });
    fireEvent.change(screen.getByLabelText("Tên phòng ban"), { target: { value: "Thuế" } });
    fireEvent.click(screen.getByRole("button", { name: "Thêm phòng ban" }));
    expect(await screen.findByText(/đã tồn tại/)).toBeTruthy();
  });
});

describe("TenantsPanel", () => {
  it("#1685: badge trạng thái chuỗi có title = mã gốc", async () => {
    renderWithClient(<TenantsPanel />);
    await screen.findByText("FRT · FPT Shop");
    expect(screen.getAllByText("Đang dùng")[0].getAttribute("title")).toBe("active");
  });

  it("hiện cả chuỗi đã tắt (danh sách admin) + nói rõ không phải ranh giới bảo mật", async () => {
    renderWithClient(<TenantsPanel />);
    expect(await screen.findByText("FRT · FPT Shop")).toBeTruthy();
    expect(screen.getByRole("table").textContent).toContain("FRT · Long Châu");
    expect(screen.getByText(/không/)).toBeTruthy();
    expect(screen.getByRole("table").textContent).toContain("Đã tắt");
  });

  it("đổi trạng thái sang Đã tắt chỉ gửi status", async () => {
    renderWithClient(<TenantsPanel />);
    await screen.findByText("FRT · FPT Shop");
    fireEvent.click(screen.getAllByRole("button", { name: "Sửa" })[0]);
    fireEvent.change(await screen.findByLabelText("Trạng thái của fptshop"), { target: { value: "inactive" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu" }));
    await waitFor(() => expect(adminApi.updateTenant).toHaveBeenCalledWith("fptshop", { status: "inactive" }));
  });

  it("chuỗi cha: hiện cạnh hiện tại, đổi/bỏ chỉ gửi parent_slug", async () => {
    renderWithClient(<TenantsPanel />);
    await screen.findByText("FRT · FPT Shop");
    expect(screen.getByRole("table").textContent).toContain("frt");
    fireEvent.click(screen.getAllByRole("button", { name: "Sửa" })[0]);
    const select = await screen.findByLabelText("Chuỗi cha của fptshop");
    // không tự chọn chính nó
    expect([...(select as HTMLSelectElement).options].map((o) => o.value)).not.toContain("fptshop");
    fireEvent.change(select, { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu" }));
    await waitFor(() => expect(adminApi.updateTenant).toHaveBeenCalledWith("fptshop", { parent_slug: "" }));
  });

  it("chuỗi cha tạo vòng ⇒ hiện lỗi 422 của server", async () => {
    vi.mocked(adminApi.updateTenant).mockRejectedValueOnce(new ApiError(422, "ERR", JSON.stringify({
      code: "VALIDATION_ERROR", detail: "parent cycle: long_chau → fptshop → long_chau",
    })));
    renderWithClient(<TenantsPanel />);
    await screen.findByText("FRT · FPT Shop");
    fireEvent.click(screen.getAllByRole("button", { name: "Sửa" })[0]);
    fireEvent.change(await screen.findByLabelText("Chuỗi cha của fptshop"), { target: { value: "long_chau" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu" }));
    expect(await screen.findByText(/parent cycle/)).toBeTruthy();
  });

  it("tạo chuỗi gửi slug + tên hiển thị", async () => {
    renderWithClient(<TenantsPanel />);
    await screen.findByText("FRT · FPT Shop");
    fireEvent.click(screen.getByRole("button", { name: "+ Thêm chuỗi" }));
    fireEvent.change(await screen.findByLabelText("Mã (slug)"), { target: { value: "new_chain" } });
    fireEvent.change(screen.getByLabelText("Tên hiển thị"), { target: { value: "Chuỗi mới" } });
    fireEvent.click(screen.getByRole("button", { name: "Thêm chuỗi" }));
    await waitFor(() =>
      expect(adminApi.createTenant).toHaveBeenCalledWith({
        slug: "new_chain", display_name: "Chuỗi mới", sub_label: undefined,
      }));
  });
});

describe("DomainsPanel", () => {
  it("#1685: badge trạng thái có title = mã gốc; trạng thái LẠ hiện mã làm đẹp và vẫn rê chuột thấy mã gốc", async () => {
    vi.mocked(adminApi.adminListDomains).mockResolvedValue([
      DOMAINS[0], { ...DOMAINS[1], status: "pending_review" as never },
    ]);
    renderWithClient(<DomainsPanel selected={null} onSelect={() => {}} />);
    await screen.findByText("Tài chính");
    const odd = screen.getByText("Pending review");
    expect(odd.getAttribute("title")).toBe("pending_review");
    expect(screen.getAllByText("Đang dùng")[0].getAttribute("title")).toBe("active");
  });

  it("#1728: bấm Tắt chỉ mở hộp xác nhận — chưa gửi PUT; Huỷ/Esc không gửi", async () => {
    renderWithClient(<DomainsPanel selected={null} onSelect={() => {}} />);
    await screen.findByText("Tài chính");
    fireEvent.click(screen.getAllByRole("button", { name: "Tắt" })[0]);
    const dialog = await screen.findByRole("dialog", { name: /Tắt lĩnh vực Tài chính\?/ });
    expect(dialog.getAttribute("aria-modal")).toBe("true");
    expect(adminApi.updateDomain).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Huỷ" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(adminApi.updateDomain).not.toHaveBeenCalled();
  });

  it("#1728: xác nhận trong hộp mới gửi status=inactive", async () => {
    renderWithClient(<DomainsPanel selected={null} onSelect={() => {}} />);
    await screen.findByText("Tài chính");
    fireEvent.click(screen.getAllByRole("button", { name: "Tắt" })[0]);
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Tắt lĩnh vực" }));
    await waitFor(() => expect(adminApi.updateDomain).toHaveBeenCalledWith("finance", { status: "inactive" }));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("#1728: Bật lại lĩnh vực không cần xác nhận", async () => {
    vi.mocked(adminApi.adminListDomains).mockResolvedValue([{ ...DOMAINS[0], status: "inactive" }]);
    renderWithClient(<DomainsPanel selected={null} onSelect={() => {}} />);
    await screen.findByText("Tài chính");
    fireEvent.click(screen.getByRole("button", { name: "Bật" }));
    await waitFor(() => expect(adminApi.updateDomain).toHaveBeenCalledWith("finance", { status: "active" }));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("#1697: trạng thái ngoài active/inactive hiện mã làm đẹp, không in mã máy thô", async () => {
    vi.mocked(adminApi.adminListDomains).mockResolvedValue([
      { ...DOMAINS[0], slug: "odd", name: "Lĩnh vực lạ", status: "disabled" },
    ]);
    renderWithClient(<DomainsPanel selected={null} onSelect={() => {}} />);
    await screen.findByText("Lĩnh vực lạ");
    expect(screen.getByText("Disabled")).toBeTruthy();
    expect(screen.queryByText("disabled")).toBeNull();
  });

  it("chọn một lĩnh vực để quản trị tuân thủ gọi onSelect", async () => {
    const onSelect = vi.fn();
    renderWithClient(<DomainsPanel selected={null} onSelect={onSelect} />);
    await screen.findByText("Tài chính");
    fireEvent.click(screen.getAllByRole("button", { name: "Quản trị tuân thủ" })[0]);
    expect(onSelect).toHaveBeenCalledWith("finance");
  });
});

describe("DomainGovernancePanel", () => {
  it("nạp hồ sơ NIST theo nhóm nghiệp vụ + nói rõ ảnh hưởng chung nhóm", async () => {
    renderWithClient(<DomainGovernancePanel slug="finance" />);
    const controls = await screen.findByLabelText("Control bắt buộc (mỗi dòng một mã)");
    expect((controls as HTMLTextAreaElement).value).toBe("AC-2\nAU-6");
    expect((screen.getByLabelText("Mức uỷ quyền tối đa") as HTMLSelectElement).value).toBe("L3");
    expect(screen.getByText(/Nhóm finance · phiên bản 2 · sửa bởi khoipd/)).toBeTruthy();
    expect(screen.getByText(/mọi lĩnh vực cùng nhóm/)).toBeTruthy();
  });

  it("lưu NIST gửi mảng control đã tách dòng + các ngưỡng dạng số", async () => {
    renderWithClient(<DomainGovernancePanel slug="finance" />);
    const controls = await screen.findByLabelText("Control bắt buộc (mỗi dòng một mã)");
    fireEvent.change(controls, { target: { value: "AC-2\n\n  AU-6  \nSI-4" } });
    fireEvent.change(screen.getByLabelText("Mức uỷ quyền tối đa"), { target: { value: "L4" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu hồ sơ NIST" }));
    await waitFor(() =>
      expect(adminApi.updateNist).toHaveBeenCalledWith("finance", {
        mandatory_controls: ["AC-2", "AU-6", "SI-4"],
        delegation_max: "L4",
        confidence_threshold: 0.8,
        amount_threshold_vnd: 50000000,
      }));
    expect(await screen.findByText(/Đã lưu hồ sơ NIST — phiên bản 3/)).toBeTruthy();
  });

  it("policy che dữ liệu: sửa một cờ rồi lưu gửi kèm feature", async () => {
    renderWithClient(<DomainGovernancePanel slug="finance" />);
    expect(await screen.findByText("intake")).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Che giá trị mẫu"));
    fireEvent.click(screen.getByRole("button", { name: "Lưu" }));
    await waitFor(() =>
      expect(adminApi.updateRedaction).toHaveBeenCalledWith("finance", {
        feature: "intake", mask_identity: true, mask_sample_values: true, preserve_deidentified_amounts: false,
      }));
    expect(await screen.findByText(/Đã lưu policy che dữ liệu .*intake.* phiên bản 2/)).toBeTruthy();
  });
});

describe("TenantDomainsPanel", () => {
  it("chưa có ràng buộc ⇒ nói rõ tenant được dùng MỌI lĩnh vực", async () => {
    renderWithClient(<TenantDomainsPanel />);
    expect(await screen.findByText(/mọi lĩnh vực/)).toBeTruthy();
    const table = await screen.findByRole("table");
    expect(table.textContent).toContain("Chưa ràng buộc (mặc định được dùng)");
  });

  it("bật một lĩnh vực cho chuỗi đang chọn gửi upsert", async () => {
    renderWithClient(<TenantDomainsPanel />);
    await screen.findByText("Tài chính");
    fireEvent.click(screen.getAllByRole("button", { name: "Bật cho chuỗi này" })[0]);
    await waitFor(() =>
      expect(adminApi.setTenantDomain).toHaveBeenCalledWith("fptshop", "finance", true));
    expect(await screen.findByText(/Đã bật lĩnh vực finance cho chuỗi fptshop/)).toBeTruthy();
  });

  it("đổi chuỗi đích nạp lại ràng buộc của chuỗi đó", async () => {
    renderWithClient(<TenantDomainsPanel />);
    await screen.findByText("Tài chính");
    fireEvent.change(screen.getByLabelText("Chuỗi (tenant)"), { target: { value: "long_chau" } });
    await waitFor(() => expect(adminApi.listTenantDomains).toHaveBeenCalledWith("long_chau"));
  });
});
