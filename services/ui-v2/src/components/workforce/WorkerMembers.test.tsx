/**
 * Màn thành viên của nhân viên số (spec v3-teach-byot O-3, phần giao diện).
 *
 * Hợp đồng được chốt theo `services/api/routes_worker_members.py` (đã đọc cả hai
 * phía — rules §8.5): list trả `{members, count, has_roster, can_manage}`; thu
 * hồi là `DELETE /workers/{id}/members/{member_id}` (theo **id**, không theo
 * body — một người có thể giữ nhiều vai trò); `member_label` là chuỗi hiển thị
 * đã được backend giải (`ou_…` → tên bộ phận tiếng Việt).
 *
 * Test đỏ khi gỡ đúng luật:
 *   • đọc danh sách lỗi ⇒ PHẢI báo lỗi, KHÔNG hiện "chưa giao cho ai" (gỡ nhánh
 *     `isError` ⇒ người dùng tin là chưa giao ai trong khi có thể đã giao);
 *   • thu hồi gửi `member.id` của ĐÚNG dòng được bấm;
 *   • `can_manage=false` ⇒ không có biểu mẫu thêm và không có nút thu hồi.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { WorkerMembers } from "@/components/workforce/WorkerMembers";
import { workerMembersApi, type WorkerMember, type WorkerMemberList } from "@/lib/workforceApi";
import { ApiError } from "@/lib/http";

vi.mock("@/lib/workforceApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/workforceApi")>();
  return {
    ...actual,
    workerMembersApi: { list: vi.fn(), add: vi.fn(), revoke: vi.fn() },
  };
});

const MEMBERS: WorkerMember[] = [
  {
    id: "wm_001", worker_id: "wk_1",
    member_kind: "user", member_ref: "finance.lead", member_label: "finance.lead", role: "owner",
    granted_by: "admin.platform", granted_at: "2026-10-17T08:00:00Z",
  },
  {
    id: "wm_002", worker_id: "wk_1",
    member_kind: "org_unit", member_ref: "ou_3f91c2",
    member_label: "Bộ phận Đối soát", role: "user",
  },
];

function listResult(partial: Partial<WorkerMemberList> = {}): WorkerMemberList {
  return { members: MEMBERS, canManage: true, hasRoster: true, ...partial };
}

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <WorkerMembers workerId="wk_1" />
    </QueryClientProvider>,
  );
}

describe("WorkerMembers — người được giao", () => {
  beforeEach(() => vi.clearAllMocks());

  it("hiện từng thành viên với vai trò, loại, và NHÃN đã giải (không phải mã bộ phận)", async () => {
    vi.mocked(workerMembersApi.list).mockResolvedValue(listResult());
    renderPanel();

    expect(await screen.findByText("finance.lead")).toBeTruthy();
    // Nhãn vai trò cũng có trong ô chọn vai trò của biểu mẫu, nên lấy danh sách làm phạm vi.
    const rows = screen.getAllByRole("listitem");
    expect(rows).toHaveLength(2);
    expect(within(rows[0]).getByText("Quản lý")).toBeTruthy();
    expect(within(rows[0]).getByText(/do admin.platform giao/)).toBeTruthy();
    // Bộ phận hiện TÊN, không hiện `ou_3f91c2`.
    expect(within(rows[1]).getByText("Bộ phận Đối soát")).toBeTruthy();
    expect(screen.queryByText("ou_3f91c2")).toBeNull();
    // Khớp CHÍNH XÁC dòng loại ("Bộ phận"), không phải nhãn "Bộ phận Đối soát".
    expect(within(rows[1]).getByText("Bộ phận")).toBeTruthy();
  });

  it("chưa giao cho ai ⇒ nói rõ là chưa giao", async () => {
    vi.mocked(workerMembersApi.list).mockResolvedValue(
      listResult({ members: [], hasRoster: false }),
    );
    renderPanel();
    expect(await screen.findByText(/Chưa giao cho ai/)).toBeTruthy();
  });

  it("đọc không được ⇒ BÁO LỖI, không hiện 'chưa giao cho ai'", async () => {
    vi.mocked(workerMembersApi.list).mockRejectedValue(
      new ApiError(403, "Forbidden", JSON.stringify({ detail: { detail: "Bạn không có quyền xem." } })),
    );
    renderPanel();

    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.queryByText(/Chưa giao cho ai/)).toBeNull();
  });

  it("giao cho một người gửi đúng body", async () => {
    const user = userEvent.setup();
    vi.mocked(workerMembersApi.list).mockResolvedValue(listResult({ members: [] }));
    vi.mocked(workerMembersApi.add).mockResolvedValue(MEMBERS[0]);
    renderPanel();

    await screen.findByText(/Chưa giao cho ai/);
    await user.type(screen.getByLabelText("Tài khoản người dùng"), "finance.operator");
    await user.selectOptions(screen.getByLabelText("Vai trò"), "approver");
    await user.click(screen.getByRole("button", { name: /Giao việc/ }));

    await waitFor(() => expect(workerMembersApi.add).toHaveBeenCalledWith("wk_1", {
      member_kind: "user", member_ref: "finance.operator", role: "approver",
    }));
  });

  it("giao cho cả bộ phận đổi nhãn ô nhập và gửi member_kind=org_unit", async () => {
    const user = userEvent.setup();
    vi.mocked(workerMembersApi.list).mockResolvedValue(listResult({ members: [] }));
    vi.mocked(workerMembersApi.add).mockResolvedValue(MEMBERS[1]);
    renderPanel();

    await screen.findByText(/Chưa giao cho ai/);
    await user.click(screen.getByRole("radio", { name: "Bộ phận" }));
    await user.type(screen.getByLabelText("Mã bộ phận"), "finance-tax");
    await user.click(screen.getByRole("button", { name: /Giao việc/ }));

    await waitFor(() => expect(workerMembersApi.add).toHaveBeenCalledWith("wk_1", {
      member_kind: "org_unit", member_ref: "finance-tax", role: "user",
    }));
  });

  it("chưa nhập gì ⇒ nút giao việc bị khoá", async () => {
    vi.mocked(workerMembersApi.list).mockResolvedValue(listResult({ members: [] }));
    renderPanel();
    await screen.findByText(/Chưa giao cho ai/);
    expect(screen.getByRole("button", { name: /Giao việc/ })).toHaveProperty("disabled", true);
  });

  it("thu hồi gửi ID của DÒNG được bấm (không phải dòng đầu)", async () => {
    const user = userEvent.setup();
    vi.mocked(workerMembersApi.list).mockResolvedValue(listResult());
    vi.mocked(workerMembersApi.revoke).mockResolvedValue({ revoked: true });
    renderPanel();

    await screen.findByText("Bộ phận Đối soát");
    await user.click(screen.getByRole("button", { name: /Thu hồi Người dùng của Bộ phận Đối soát/ }));
    const dialog = await screen.findByRole("dialog", { name: "Thu hồi quyền" });
    await user.click(within(dialog).getByRole("button", { name: "Thu hồi" }));

    await waitFor(() => expect(workerMembersApi.revoke).toHaveBeenCalledWith("wk_1", "wm_002"));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("TD-0532: bấm thu hồi CHỈ mở hộp xác nhận; Huỷ ⇒ không gọi API", async () => {
    const user = userEvent.setup();
    vi.mocked(workerMembersApi.list).mockResolvedValue(listResult());
    renderPanel();

    await screen.findByText("Bộ phận Đối soát");
    await user.click(screen.getByRole("button", { name: /Thu hồi Người dùng của Bộ phận Đối soát/ }));
    const dialog = await screen.findByRole("dialog", { name: "Thu hồi quyền" });
    expect(within(dialog).getByText("Bộ phận Đối soát")).toBeTruthy();
    expect(workerMembersApi.revoke).not.toHaveBeenCalled();

    await user.click(within(dialog).getByRole("button", { name: "Huỷ" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(workerMembersApi.revoke).not.toHaveBeenCalled();
  });

  it("không có quyền sửa (can_manage=false) ⇒ chỉ xem: không biểu mẫu, không nút thu hồi", async () => {
    vi.mocked(workerMembersApi.list).mockResolvedValue(listResult({ canManage: false }));
    renderPanel();

    await screen.findByText("finance.lead");
    expect(screen.queryByRole("button", { name: /Giao việc/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Thu hồi/ })).toBeNull();
    expect(screen.getByText(/chỉ có quyền xem/)).toBeTruthy();
  });
});
