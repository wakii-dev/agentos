/** Test màn "Quyền theo vai trò" (ma trận RBAC) và màn "Ngưỡng duyệt". */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApiError } from "@/lib/http";
import { adminApi, type ApprovalPolicy, type RbacPermission } from "@/lib/adminApi";
import { setShowRoleCodes } from "@/lib/roleLabels";
import { RbacMatrixPanel } from "@/components/admin/RbacMatrixPanel";
import { PolicyThresholdsPanel } from "@/components/admin/PolicyThresholdsPanel";

vi.mock("@/lib/adminApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/adminApi")>();
  return {
    ...actual,
    adminApi: {
      listRbacPermissions: vi.fn(), setRbacPermission: vi.fn(), listRoles: vi.fn(),
      getApprovalPolicy: vi.fn(), setApprovalPolicy: vi.fn(),
    },
  };
});

const ROLES = ["platform.admin", "finance.tax_lead", "hr.lead"];

const PERMS: RbacPermission[] = [
  {
    permission_key: "rbac.admin", label: "Quản trị ma trận RBAC",
    roles: ["platform.admin"], default_roles: ["platform.admin"],
    admin_floor: true, open_to_all: false, source: "default", version: 1, updated_by: "seed", updated_at: null,
  },
  {
    permission_key: "policy.read", label: "Đọc policy",
    roles: ["platform.admin", "finance.tax_lead"], default_roles: ["platform.admin"],
    admin_floor: false, open_to_all: false, source: "db", version: 3, updated_by: "khoipd", updated_at: null,
  },
  {
    permission_key: "runs.read", label: "Xem ca làm",
    roles: ROLES, default_roles: ["platform.admin"],
    admin_floor: false, open_to_all: true, source: "open_all", version: 1, updated_by: "seed", updated_at: null,
  },
];

const POLICY: ApprovalPolicy = { auto_approve_below: 1000000, escalation_threshold: 50000000, max_approvers: 3 };

function renderWithClient(node: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>{node}</MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  setShowRoleCodes(false);
  vi.clearAllMocks();
  vi.mocked(adminApi.listRbacPermissions).mockResolvedValue(PERMS);
  vi.mocked(adminApi.listRoles).mockResolvedValue(ROLES);
  vi.mocked(adminApi.getApprovalPolicy).mockResolvedValue(POLICY);
  vi.mocked(adminApi.setApprovalPolicy).mockResolvedValue({ ok: true });
});

describe("RbacMatrixPanel", () => {
  it("hiện từng permission với vai trò hiện hành và nhãn nguồn", async () => {
    renderWithClient(<RbacMatrixPanel />);
    expect(await screen.findByText("Quản trị ma trận RBAC")).toBeTruthy();
    const table = screen.getByRole("table");
    expect(table.textContent).toContain("Quản trị ma trận RBAC");
    expect(table.textContent).toContain("Mặc định nền tảng");
    expect(table.textContent).toContain("Đã tuỳ chỉnh");
    expect(table.textContent).toContain("Có sàn admin");
  });

  it("cột Quyền: tên hiển thị trước, mã chỉ ở title và hiện khi bật 'Hiện mã' (#1684)", async () => {
    renderWithClient(<RbacMatrixPanel />);
    const name = await screen.findByText("Quản trị ma trận RBAC");
    const table = screen.getByRole("table");
    expect(name.closest("[title]")!.getAttribute("title")).toBe("rbac.admin");
    expect(table.textContent).not.toContain("rbac.admin");
    expect(table.textContent).not.toContain("policy.read");
    fireEvent.click(screen.getByRole("button", { name: /Hiện mã/ }));
    expect(within(table).getByText("rbac.admin")).toBeTruthy();
    // Tên vẫn đứng trước mã trong cùng ô.
    const cell = name.closest("td")!;
    expect(cell.textContent!.indexOf("Quản trị ma trận RBAC")).toBeLessThan(cell.textContent!.indexOf("rbac.admin"));
    fireEvent.click(screen.getByRole("button", { name: /Hiện mã/ }));
    expect(table.textContent).not.toContain("rbac.admin");
  });

  it("nhãn rỗng ⇒ mã làm đẹp, không để ô trống hay lộ mã thô (#1684)", async () => {
    vi.mocked(adminApi.listRbacPermissions).mockResolvedValue([{ ...PERMS[0]!, permission_key: "new.thing_read", label: "" }]);
    renderWithClient(<RbacMatrixPanel />);
    expect(await screen.findByText("New thing read")).toBeTruthy();
    expect(screen.getByRole("table").textContent).not.toContain("new.thing_read");
  });

  it("permission mở cho mọi vai trò là CHỈ ĐỌC (không có nút sửa)", async () => {
    renderWithClient(<RbacMatrixPanel />);
    await screen.findByText("Xem ca làm");
    const table = screen.getByRole("table");
    expect(table.textContent).toContain("Mọi vai trò đã đăng nhập");
    expect(table.textContent).toContain("Chỉ đọc");
    // 3 permission nhưng chỉ 2 cái sửa được.
    expect(screen.getAllByRole("button", { name: "Sửa" })).toHaveLength(2);
  });

  it("sửa rồi lưu gửi tập vai trò mới cho đúng permission", async () => {
    vi.mocked(adminApi.setRbacPermission).mockResolvedValue({ ...PERMS[0], version: 2, source: "db" });
    renderWithClient(<RbacMatrixPanel />);
    await screen.findByText("Quản trị ma trận RBAC");
    fireEvent.click(screen.getAllByRole("button", { name: "Sửa" })[0]);
    fireEvent.click(await screen.findByRole("checkbox", { name: "Trưởng nhóm Thuế" }));
    fireEvent.click(screen.getByRole("button", { name: "Lưu" }));
    await waitFor(() =>
      expect(adminApi.setRbacPermission).toHaveBeenCalledWith("rbac.admin", ["platform.admin", "finance.tax_lead"]));
    expect(await screen.findByText(/Đã lưu quyền Quản trị ma trận RBAC — phiên bản 2/)).toBeTruthy();
  });

  it("bỏ hết vai trò ⇒ chặn lưu tại FE và nói lý do (backend cũng từ chối)", async () => {
    renderWithClient(<RbacMatrixPanel />);
    await screen.findByText("Quản trị ma trận RBAC");
    fireEvent.click(screen.getAllByRole("button", { name: "Sửa" })[0]);
    fireEvent.click(await screen.findByRole("checkbox", { name: "Quản trị nền tảng" }));
    expect(screen.getByText(/Phải chọn ít nhất một vai trò/)).toBeTruthy();
    expect((screen.getByRole("button", { name: "Lưu" }) as HTMLButtonElement).disabled).toBe(true);
    expect(adminApi.setRbacPermission).not.toHaveBeenCalled();
  });

  it("422 mất sàn platform.admin hiện thông điệp của backend", async () => {
    vi.mocked(adminApi.setRbacPermission).mockRejectedValue(
      new ApiError(422, "Unprocessable", JSON.stringify({
        code: "VALIDATION_ERROR",
        detail: "platform.admin không thể bị xoá khỏi permission lớp admin.",
      })),
    );
    renderWithClient(<RbacMatrixPanel />);
    await screen.findByText("Quản trị ma trận RBAC");
    fireEvent.click(screen.getAllByRole("button", { name: "Sửa" })[0]);
    fireEvent.click(await screen.findByRole("checkbox", { name: "Trưởng nhóm Nhân sự" }));
    fireEvent.click(screen.getByRole("button", { name: "Lưu" }));
    expect(await screen.findByText(/không thể bị xoá khỏi permission lớp admin/)).toBeTruthy();
  });

  it("“Đặt lại về mặc định” nạp đúng tập default của permission", async () => {
    renderWithClient(<RbacMatrixPanel />);
    await screen.findByText("Đọc policy");
    fireEvent.click(screen.getAllByRole("button", { name: "Sửa" })[1]);
    const taxLead = await screen.findByRole("checkbox", { name: "Trưởng nhóm Thuế" });
    expect((taxLead as HTMLInputElement).checked).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Đặt lại về mặc định" }));
    expect((screen.getByRole("checkbox", { name: "Trưởng nhóm Thuế" }) as HTMLInputElement).checked).toBe(false);
    expect((screen.getByRole("checkbox", { name: "Quản trị nền tảng" }) as HTMLInputElement).checked).toBe(true);
  });
});

describe("PolicyThresholdsPanel", () => {
  it("nạp form từ giá trị server và nói rõ ngưỡng chưa được áp tự động", async () => {
    renderWithClient(<PolicyThresholdsPanel />);
    const auto = await screen.findByLabelText("Tự động duyệt khi giá trị dưới");
    await waitFor(() => expect((auto as HTMLInputElement).value).toBe("1000000"));
    expect((screen.getByLabelText("Số người duyệt tối đa") as HTMLInputElement).value).toBe("3");
    expect(screen.getByText(/chưa áp dụng tự động/)).toBeTruthy();
  });

  it("lưu gửi ba số dưới dạng number", async () => {
    renderWithClient(<PolicyThresholdsPanel />);
    await screen.findByLabelText("Tự động duyệt khi giá trị dưới");
    fireEvent.change(screen.getByLabelText("Số người duyệt tối đa"), { target: { value: "5" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu ngưỡng" }));
    await waitFor(() =>
      expect(adminApi.setApprovalPolicy).toHaveBeenCalledWith({
        auto_approve_below: 1000000, escalation_threshold: 50000000, max_approvers: 5,
      }));
    expect(await screen.findByText("Đã lưu ngưỡng duyệt.")).toBeTruthy();
  });

  it("giá trị vi phạm ràng buộc của ô (max_approvers = 0) KHÔNG gửi request", async () => {
    // `min=1` trên ô số là chặn sớm ngay ở trình duyệt: submit bị huỷ nên không
    // có lượt gọi nào. Backend vẫn là cổng validate cuối (POLICY_INVALID 422) —
    // đây chỉ là lớp chặn trước để không tạo request chắc chắn sai.
    renderWithClient(<PolicyThresholdsPanel />);
    await screen.findByLabelText("Tự động duyệt khi giá trị dưới");
    fireEvent.change(screen.getByLabelText("Số người duyệt tối đa"), { target: { value: "0" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu ngưỡng" }));
    await waitFor(() => expect(adminApi.setApprovalPolicy).not.toHaveBeenCalled());
  });

  it("lỗi từ backend khi lưu (403 thiếu quyền) hiện thành chữ, không im lặng", async () => {
    vi.mocked(adminApi.setApprovalPolicy).mockRejectedValue(
      new ApiError(403, "Forbidden", JSON.stringify({
        code: "FORBIDDEN",
        detail: "Thiếu quyền rbac.admin cho thao tác này.",
        resolution: { detail: "Liên hệ quản trị nền tảng." },
      })),
    );
    renderWithClient(<PolicyThresholdsPanel />);
    await screen.findByLabelText("Tự động duyệt khi giá trị dưới");
    fireEvent.click(screen.getByRole("button", { name: "Lưu ngưỡng" }));
    expect(await screen.findByText(/Thiếu quyền rbac.admin/)).toBeTruthy();
  });

  it("GET lỗi ⇒ hiện lỗi thay vì form rỗng", async () => {
    vi.mocked(adminApi.getApprovalPolicy).mockRejectedValue(new ApiError(503, "Unavailable", ""));
    renderWithClient(<PolicyThresholdsPanel />);
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.queryByLabelText("Số người duyệt tối đa")).toBeNull();
  });
});
