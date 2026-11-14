/**
 * "Nhân sự của phòng" (spec cross-tenant-staff R-2 · R-3 · R-4 · R-12 · R-13).
 *
 * Khoá: loading / rỗng / lỗi; cấp gửi đúng (người, đơn vị); gỡ cần xác nhận trong hộp thoại
 * và gửi kèm ghi chú; dòng chuyển từ PAT nhóm có nhãn nguồn; tin FPT Chat gửi lỗi ⇒ cảnh báo
 * không chặn; cấp lặp lại ⇒ "không có gì thay đổi".
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { type ReactNode } from "react";
import { ApiError } from "@/lib/http";
import { peopleApi, type DepartmentStaff } from "@/lib/peopleApi";
import { DepartmentStaffPage } from "./DepartmentStaff";

vi.mock("@/lib/peopleApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/peopleApi")>();
  return { ...actual, peopleApi: { departmentStaff: vi.fn(), grant: vi.fn(), revoke: vi.fn() } };
});

const api = vi.mocked(peopleApi);

const GRANT = {
  id: "xts_1", target_tenant: "long_chau", status: "active" as const, source: "migration" as const,
  granted_by: "system:migration", granted_at: "2026-11-14T00:00:00+00:00", revoked_by: null, revoked_at: null,
  last_used_at: null as string | null,
};
const STAFF: DepartmentStaff = {
  home_tenant: "fptshop", tenants_selectable: ["long_chau"], dept_keys: ["ams"],
  items: [
    { username: "monitor.x", name: "Monitor X", email: "x@example.com", roles_in_scope: ["ams.operator"], grants: [] },
    { username: "monitor.y", name: "Monitor Y", email: "y@example.com", roles_in_scope: ["ams.approver"], grants: [GRANT] },
  ],
};

function wrap(node: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}><MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
}

beforeEach(() => {
  vi.clearAllMocks();
  api.departmentStaff.mockResolvedValue(STAFF);
});

describe("Nhân sự của phòng", () => {
  it("hiện phòng đang quản lý, người trong phòng và nhãn nguồn của dòng chuyển đổi", async () => {
    wrap(<DepartmentStaffPage />);
    expect(screen.getByText("Đang tải nhân sự của phòng…")).toBeTruthy();
    await screen.findByText("Monitor X");
    expect(screen.getByText("Phòng đang quản lý: ams · đơn vị gốc fptshop")).toBeTruthy();
    expect(screen.getByText("Chỉ làm việc ở đơn vị gốc")).toBeTruthy();
    expect(screen.getByText("Chuyển từ PAT nhóm")).toBeTruthy();
    expect(screen.getByText("Đã cấp mọi đơn vị")).toBeTruthy(); // monitor.y đã có long_chau
  });

  it("OQ-12: cột Lần dùng gần nhất — ngày giờ khi đã dùng, \"chưa dùng\" khi chưa", async () => {
    const used = { ...GRANT, id: "xts_2", target_tenant: "long_chau", source: "lead" as const,
      last_used_at: "2026-11-14T09:30:00+00:00" };
    api.departmentStaff.mockResolvedValue({ ...STAFF, tenants_selectable: ["long_chau", "ho_x"],
      items: [{ ...STAFF.items[0], grants: [used] }, STAFF.items[1]] });
    wrap(<DepartmentStaffPage />);
    expect(await screen.findByRole("columnheader", { name: "Lần dùng gần nhất" })).toBeTruthy();
    expect(screen.getByText("long_chau: chưa dùng")).toBeTruthy(); // monitor.y
    const cell = screen.getByText(/^long_chau: (?!chưa)/);
    expect(cell.textContent).toMatch(/2026|14/); // formatted, not the raw ISO string
    expect(cell.textContent).not.toContain("T09:30");
  });

  it("phòng chưa có ai ⇒ trạng thái rỗng", async () => {
    api.departmentStaff.mockResolvedValue({ ...STAFF, items: [] });
    wrap(<DepartmentStaffPage />);
    await screen.findByText("Phòng chưa có nhân sự nào trong danh bạ");
  });

  it("danh bạ lỗi ⇒ báo lỗi, không giả vờ phòng rỗng", async () => {
    api.departmentStaff.mockRejectedValue(new ApiError(503, "unavailable", JSON.stringify({
      code: "KEYCLOAK_UNAVAILABLE", detail: "Dịch vụ quản lý người dùng không phản hồi." })));
    wrap(<DepartmentStaffPage />);
    expect((await screen.findByRole("alert")).textContent).toContain("không phản hồi");
    expect(screen.queryByText("Phòng chưa có nhân sự nào trong danh bạ")).toBeNull();
  });

  it("cấp gửi đúng người + đơn vị; tin gửi lỗi ⇒ cảnh báo không chặn", async () => {
    api.grant.mockResolvedValue({ grant: { ...GRANT, source: "lead" }, notification: { outcome: "failed", error: "boom" } });
    wrap(<DepartmentStaffPage />);
    fireEvent.change(await screen.findByLabelText("Đơn vị cấp thêm cho monitor.x"), { target: { value: "long_chau" } });
    fireEvent.click(screen.getByRole("button", { name: "Cấp quyền làm việc ở đơn vị đã chọn cho monitor.x" }));
    await waitFor(() => expect(api.grant).toHaveBeenCalledWith("monitor.x", "long_chau"));
    await screen.findByText("Đã cấp cho monitor.x làm việc ở long_chau.");
    expect(screen.getByText(/Chưa gửi được tin FPT Chat cho người này \(failed\)/)).toBeTruthy();
  });

  it("cấp lặp lại (notification null) ⇒ không có gì thay đổi, không cảnh báo", async () => {
    api.grant.mockResolvedValue({ grant: GRANT, notification: null });
    wrap(<DepartmentStaffPage />);
    fireEvent.change(await screen.findByLabelText("Đơn vị cấp thêm cho monitor.x"), { target: { value: "long_chau" } });
    fireEvent.click(screen.getByRole("button", { name: "Cấp quyền làm việc ở đơn vị đã chọn cho monitor.x" }));
    await screen.findByText("Không có gì thay đổi — quyền này đã ở trạng thái đó.");
    expect(screen.queryByText(/Chưa gửi được tin FPT Chat/)).toBeNull();
  });

  it("gỡ cần xác nhận trong hộp thoại và gửi kèm ghi chú", async () => {
    api.revoke.mockResolvedValue({ grant: { ...GRANT, status: "revoked" }, woken_runs: [],
      notification: { outcome: "sent", error: "" } });
    wrap(<DepartmentStaffPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Gỡ quyền làm việc ở long_chau của monitor.y" }));
    expect(api.revoke).not.toHaveBeenCalled();
    const dialog = await screen.findByRole("dialog");
    expect(dialog.textContent).toContain("Gỡ quyền làm việc ở long_chau?");
    fireEvent.change(screen.getByLabelText("Ghi chú gửi kèm (tuỳ chọn)"), { target: { value: " hết dự án " } });
    fireEvent.click(screen.getByRole("button", { name: "Gỡ quyền" }));
    await waitFor(() => expect(api.revoke).toHaveBeenCalledWith("xts_1", "hết dự án"));
    await screen.findByText("Đã gỡ quyền làm việc ở long_chau của monitor.y.");
  });
});
