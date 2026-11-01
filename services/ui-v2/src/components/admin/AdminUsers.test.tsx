/**
 * Test màn "Người dùng" + vỏ `AdminPage`.
 *
 * Giữ nhãn/parse lỗi thật, chỉ stub phương thức mạng (cùng mẫu
 * `GuardAdmin.test.tsx`), để đường đi từ lỗi backend → chữ trên màn được kiểm
 * đúng như lúc chạy.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApiError } from "@/lib/http";
import { adminApi, type AdminUser } from "@/lib/adminApi";
import { UsersPanel } from "@/components/admin/UsersPanel";
import { AdminPage } from "@/components/admin/AdminPage";

vi.mock("@/lib/adminApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/adminApi")>();
  return {
    ...actual,
    adminApi: {
      listUsers: vi.fn(), createUser: vi.fn(), setUserRoles: vi.fn(), setUserEnabled: vi.fn(),
      listRoles: vi.fn(), listTenants: vi.fn(),
    },
  };
});

const USERS: AdminUser[] = [
  {
    id: "u1", username: "finance.lead", name: "Lê Tài Chính", email: "finance.lead@local",
    department: "tax", chain: "fptshop", roles: ["finance.tax_lead"], enabled: true,
  },
  {
    id: "u2", username: "hr.ops", name: "Trần Nhân Sự", email: "hr.ops@local",
    department: "hr", chain: "long_chau", roles: [], enabled: false,
  },
];

const ROLES = ["platform.admin", "finance.tax_lead", "hr.lead"];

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
  vi.mocked(adminApi.listUsers).mockResolvedValue(USERS);
  vi.mocked(adminApi.listRoles).mockResolvedValue(ROLES);
  vi.mocked(adminApi.listTenants).mockResolvedValue([
    { slug: "frt", display_name: "AgentOS", sub_label: "FRT · Hội sở", logo: "F", brand_color: "", timezone: "Asia/Ho_Chi_Minh", status: "active", parent_slug: null },
    { slug: "fptshop", display_name: "AgentOS", sub_label: "FRT · FPT Shop", logo: "FS", brand_color: "", timezone: "Asia/Ho_Chi_Minh", status: "active", parent_slug: null },
  ]);
  vi.mocked(adminApi.setUserRoles).mockResolvedValue({ ok: true });
  vi.mocked(adminApi.setUserEnabled).mockResolvedValue({ ok: true });
  vi.mocked(adminApi.createUser).mockResolvedValue({ id: "u3" });
});

describe("UsersPanel", () => {
  it("hiện người dùng kèm chuỗi, vai trò và trạng thái", async () => {
    renderWithClient(<UsersPanel />);
    expect(await screen.findByText("finance.lead")).toBeTruthy();
    const table = screen.getByRole("table");
    expect(table.textContent).toContain("Lê Tài Chính");
    expect(table.textContent).toContain("fptshop");
    expect(table.textContent).toContain("Trưởng nhóm Thuế");
    expect(table.textContent).not.toContain("finance.tax_lead");
    expect(table.textContent).toContain("Đang hoạt động");
    expect(table.textContent).toContain("Đã vô hiệu hoá");
    expect(table.textContent).toContain("Chưa gán");
  });

  it("cột thao tác: hai nút nằm cạnh nhau trên một dòng, không bẻ chữ (#1708)", async () => {
    renderWithClient(<UsersPanel />);
    const edit = (await screen.findAllByRole("button", { name: "Sửa vai trò" }))[0]!;
    // Nút chặn bẻ chữ; ô thao tác co theo nội dung và hai nút không được xuống dòng/xếp dọc.
    expect(edit.className).toContain("whitespace-nowrap");
    const group = edit.parentElement!;
    expect(group.className).not.toContain("flex-wrap");
    expect(group.closest("td")!.className).toContain("whitespace-nowrap");
    expect(group.querySelectorAll("button")).toHaveLength(2);
  });

  it("tìm kiếm gọi lại API bằng tham số của endpoint (không lọc ở trình duyệt)", async () => {
    renderWithClient(<UsersPanel />);
    await screen.findByText("finance.lead");
    fireEvent.change(screen.getByLabelText("Tìm người dùng"), { target: { value: " hr " } });
    fireEvent.click(screen.getByRole("button", { name: "Tìm" }));
    await waitFor(() => expect(adminApi.listUsers).toHaveBeenCalledWith("hr"));
  });

  it("tích thêm một vai trò gửi TOÀN BỘ tập mong muốn", async () => {
    renderWithClient(<UsersPanel />);
    await screen.findByText("finance.lead");
    fireEvent.click(screen.getAllByRole("button", { name: "Sửa vai trò" })[0]);
    fireEvent.click(await screen.findByRole("checkbox", { name: "Trưởng nhóm Nhân sự" }));
    await waitFor(() =>
      expect(adminApi.setUserRoles).toHaveBeenCalledWith("u1", ["finance.tax_lead", "hr.lead"]));
    expect(await screen.findByText("Đã cập nhật vai trò.")).toBeTruthy();
  });

  it("bỏ tích một vai trò cũng gửi tập còn lại", async () => {
    renderWithClient(<UsersPanel />);
    await screen.findByText("finance.lead");
    fireEvent.click(screen.getAllByRole("button", { name: "Sửa vai trò" })[0]);
    fireEvent.click(await screen.findByRole("checkbox", { name: "Trưởng nhóm Thuế" }));
    await waitFor(() => expect(adminApi.setUserRoles).toHaveBeenCalledWith("u1", []));
  });

  it("lỗi tự-khoá (409 SELF_LOCKOUT) hiện nguyên văn thông điệp của backend", async () => {
    vi.mocked(adminApi.setUserRoles).mockRejectedValue(
      new ApiError(409, "Conflict", JSON.stringify({
        code: "SELF_LOCKOUT",
        detail: "Không thể xóa vai trò platform.admin của chính mình.",
        resolution: { detail: "Nhờ một admin khác thay đổi vai trò của bạn nếu cần." },
      })),
    );
    renderWithClient(<UsersPanel />);
    await screen.findByText("finance.lead");
    fireEvent.click(screen.getAllByRole("button", { name: "Sửa vai trò" })[0]);
    fireEvent.click(await screen.findByRole("checkbox", { name: "Trưởng nhóm Nhân sự" }));
    expect(await screen.findByText(/platform.admin của chính mình/)).toBeTruthy();
  });

  it("bấm Vô hiệu hoá chỉ mở hộp xác nhận — chưa gửi PUT (#1667)", async () => {
    renderWithClient(<UsersPanel />);
    await screen.findByText("finance.lead");
    fireEvent.click(screen.getByRole("button", { name: "Vô hiệu hoá" }));
    const dialog = await screen.findByRole("dialog", { name: /Vô hiệu hoá tài khoản finance\.lead\?/ });
    expect(dialog.getAttribute("aria-modal")).toBe("true");
    expect(adminApi.setUserEnabled).not.toHaveBeenCalled();
  });

  it("Esc / Huỷ đóng hộp xác nhận và KHÔNG gửi PUT (#1667)", async () => {
    renderWithClient(<UsersPanel />);
    await screen.findByText("finance.lead");
    fireEvent.click(screen.getByRole("button", { name: "Vô hiệu hoá" }));
    await screen.findByRole("dialog");
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    fireEvent.click(screen.getByRole("button", { name: "Vô hiệu hoá" }));
    fireEvent.click(await screen.findByRole("button", { name: "Huỷ" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(adminApi.setUserEnabled).not.toHaveBeenCalled();
  });

  it("xác nhận trong hộp mới gọi PUT enabled=false", async () => {
    renderWithClient(<UsersPanel />);
    await screen.findByText("finance.lead");
    fireEvent.click(screen.getByRole("button", { name: "Vô hiệu hoá" }));
    fireEvent.click(await screen.findByRole("button", { name: "Vô hiệu hoá tài khoản" }));
    await waitFor(() => expect(adminApi.setUserEnabled).toHaveBeenCalledWith("u1", false));
    expect(await screen.findByText("Đã vô hiệu hoá tài khoản.")).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("Mở lại tài khoản không cần xác nhận", async () => {
    renderWithClient(<UsersPanel />);
    await screen.findByText("finance.lead");
    fireEvent.click(screen.getByRole("button", { name: "Mở lại" }));
    await waitFor(() => expect(adminApi.setUserEnabled).toHaveBeenCalledWith("u2", true));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("Keycloak chết (503) nói rõ là lỗi hạ tầng, KHÔNG hiện danh sách trống", async () => {
    vi.mocked(adminApi.listUsers).mockRejectedValue(
      new ApiError(503, "Service Unavailable", JSON.stringify({
        code: "KEYCLOAK_UNAVAILABLE",
        detail: "Dịch vụ quản lý người dùng (Keycloak) tạm thời không khả dụng.",
      })),
    );
    renderWithClient(<UsersPanel />);
    expect(await screen.findByText(/lỗi hạ tầng, không phải danh sách trống/)).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("tạo người dùng gửi đúng body (chuỗi lấy từ registry, bỏ hub frt)", async () => {
    renderWithClient(<UsersPanel />);
    await screen.findByText("finance.lead");
    fireEvent.click(screen.getByRole("button", { name: "+ Thêm người dùng" }));
    fireEvent.change(await screen.findByLabelText("Tên đăng nhập"), { target: { value: "new.user" } });
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "new.user@local" } });
    fireEvent.change(screen.getByLabelText("Họ tên"), { target: { value: "Người Mới" } });

    const chain = screen.getByLabelText("Chuỗi (tenant)") as HTMLSelectElement;
    // Hub `frt` KHÔNG phải chain của người dùng (khớp `_allowed_chains` ở backend).
    expect([...chain.options].map((o) => o.value)).toEqual(["fptshop"]);

    fireEvent.click(screen.getByRole("button", { name: "Tạo người dùng" }));
    await waitFor(() =>
      expect(adminApi.createUser).toHaveBeenCalledWith({
        username: "new.user", email: "new.user@local", name: "Người Mới",
        chain: "fptshop", roles: [], temporary_password: undefined,
      }));
    expect(await screen.findByText("Đã tạo người dùng.")).toBeTruthy();
  });

  it("không có người dùng nào khớp ⇒ trạng thái rỗng có hướng dẫn", async () => {
    vi.mocked(adminApi.listUsers).mockResolvedValue([]);
    renderWithClient(<UsersPanel />);
    expect(await screen.findByText("Không có người dùng nào khớp")).toBeTruthy();
  });
});

describe("AdminPage (vỏ khu vực quản trị)", () => {
  it("thiếu quyền ⇒ cảnh báo rõ ràng, vẫn render nội dung bên dưới", async () => {
    const cap = await import("@/lib/useCapability");
    vi.spyOn(cap, "useCapability").mockReturnValue({ allowed: false, resolved: true, loading: false });
    renderWithClient(
      <AdminPage title="Người dùng" capability="rbac.admin"><p>nội dung</p></AdminPage>,
    );
    expect(await screen.findByText(/chưa được cấp quyền rbac.admin/)).toBeTruthy();
    expect(screen.getByText("nội dung")).toBeTruthy();
    vi.mocked(cap.useCapability).mockRestore();
  });

  it("thanh điều hướng nội khu chỉ hiện mục có quyền", async () => {
    const cap = await import("@/lib/useCapability");
    vi.spyOn(cap, "useCapabilitySet").mockReturnValue({
      can: (p: string) => p === "rbac.admin",
      resolved: true,
      loading: false,
    });
    renderWithClient(<AdminPage title="Người dùng" capability="rbac.admin"><p>nội dung</p></AdminPage>);
    const nav = await screen.findByRole("navigation", { name: "Khu vực quản trị hệ thống" });
    expect(nav.textContent).toContain("Người dùng");
    expect(nav.textContent).toContain("Quyền theo vai trò");
    expect(nav.textContent).not.toContain("Chuỗi (tenant)");
    vi.mocked(cap.useCapabilitySet).mockRestore();
  });
});
