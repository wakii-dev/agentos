import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { PlannedActionsPanel } from "@/components/approvals/PlannedActionsPanel";
import { approvalsApi, type Approval } from "@/lib/approvalsApi";

function approvalWith(actions: unknown): Approval {
  return {
    approval_id: "ap_x",
    run_id: "run_x",
    step_id: "s04",
    status: "pending",
    payload: { title: "Cấp quyền Jira", planned_actions: actions },
  };
}

const ACTION = {
  step_id: "s04a", server: "jira-admin", tool: "add_user_to_group", conditional: false,
  arguments: { group: "ams-dev" }, ticket: "", ticket_url: "",
};

describe("PlannedActionsPanel — gọn: chỉ câu chính + nội dung (approval-card-concise R-1, R-2)", () => {
  const FULL = {
    ...ACTION, step_id: "s05", server: "jira-write", tool: "jira_add_comment", actor: "owner", actor_name: "ams.lead",
    ticket: "TADS-1", ticket_url: "https://jira.example.com/browse/TADS-1", conditional: true,
    condition_text: "Chỉ khi ticket chưa có Monitor", action_text: "Ghi comment lên ticket",
    lines: ["Đã kiểm\nDòng hai"], arguments: { issue_key: "TADS-1", body: "Đã kiểm" },
  };

  it("không còn chi tiết kỹ thuật, vai người duyệt/thực hiện, mã ticket hay câu điều kiện", () => {
    const { container } = render(<PlannedActionsPanel approval={approvalWith([FULL])} />);
    expect(screen.queryByTestId("planned-technical")).toBeNull();
    expect(screen.queryByTestId("planned-roles")).toBeNull();
    expect(screen.queryByTestId("planned-condition")).toBeNull();
    const text = container.textContent ?? "";
    expect(text).not.toMatch(/TADS-1|jira_add_comment|issue_key|Chi tiết kỹ thuật|Người duyệt|Thực hiện bằng tài khoản|Chỉ khi ticket|Có thể không thực hiện/);
  });

  it("câu chính + dòng nội dung, dòng nhiều dòng giữ xuống dòng", () => {
    render(<PlannedActionsPanel approval={approvalWith([FULL])} />);
    expect(screen.getByTestId("planned-action").textContent).toBe("Ghi comment lên ticket");
    const lines = screen.getByTestId("planned-lines");
    expect(lines.textContent).toBe("Đã kiểm\nDòng hai");
    expect((lines.firstElementChild as HTMLElement).className).toContain("whitespace-pre-line");
  });

  it("dòng chi tiết trùng y câu chính không hiện lại", () => {
    render(<PlannedActionsPanel approval={approvalWith([{ ...FULL, lines: ["Ghi comment lên ticket", "Nội dung"] }])} />);
    expect(screen.getByTestId("planned-lines").textContent).toBe("Nội dung");
    render(<PlannedActionsPanel approval={approvalWith([{ ...FULL, step_id: "s06", lines: ["Ghi comment lên ticket"] }])} />);
    expect(screen.getAllByTestId("planned-lines")).toHaveLength(1);
  });

  it("việc chưa có nhãn ⇒ câu chung, không in tên công cụ hay tham số", () => {
    const { container } = render(<PlannedActionsPanel approval={approvalWith([{ ...ACTION, actor: "owner", actor_name: "x", unlabeled: true }])} />);
    expect(screen.getByTestId("planned-action").textContent).toBe("Thực hiện một thao tác của quy trình");
    expect(container.textContent).not.toMatch(/jira-admin|add_user_to_group|ams-dev/);
  });

  it("unlabeled mà bước có tiêu đề (action_text) ⇒ dùng tiêu đề", () => {
    render(<PlannedActionsPanel approval={approvalWith([{ ...ACTION, actor: "owner", actor_name: "x", unlabeled: true,
      action_text: "Thêm người vào nhóm quyền" }])} />);
    expect(screen.getByTestId("planned-action").textContent).toBe("Thêm người vào nhóm quyền");
  });

  it("phiếu cũ (không có action_text) ⇒ câu chính là dòng đọc được đầu tiên, không lặp lại ở dòng chi tiết", () => {
    const old = { ...FULL, action_text: undefined, lines: ["Sẽ ghi lên Jira: PL", "Dòng hai"] };
    render(<PlannedActionsPanel approval={approvalWith([old])} />);
    expect(screen.getByTestId("planned-action").textContent).toBe("Sẽ ghi lên Jira: PL");
    expect(screen.getByTestId("planned-lines").textContent).toBe("Dòng hai");
  });

  it("không có planned_actions ⇒ không render", () => {
    const { container } = render(<PlannedActionsPanel approval={approvalWith(undefined)} />);
    expect(container.textContent).toBe("");
  });
});

describe("PlannedActionsPanel — xem trước tệp sẽ đính kèm (run-form-inputs-image-preview R-6)", () => {
  it("mỗi tệp trong preview_files có nút Xem trước; bấm ⇒ lấy byte qua approvalsApi.approvalFileBlob(phiếu, tệp)", async () => {
    const blob = vi.spyOn(approvalsApi, "approvalFileBlob")
      .mockResolvedValue(new Blob([new Uint8Array([137, 80, 78, 71])], { type: "image/png" }));
    Object.assign(URL, { createObjectURL: vi.fn(() => "blob:x"), revokeObjectURL: vi.fn() });
    const files = [
      { file_id: "f1", filename: "bang-chung-1.png", content_type: "image/png" },
      { file_id: "f2", filename: "bang-chung-2.jpg", content_type: "image/jpeg" },
    ];
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}>
      <PlannedActionsPanel approval={approvalWith([{ ...ACTION, actor: "runner", actor_name: "a", preview_files: files }])} />
    </QueryClientProvider>);
    expect(screen.getByText("Tệp sẽ đính kèm")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Xem trước bang-chung-1.png" })).toBeTruthy();
    await userEvent.setup().click(screen.getByRole("button", { name: "Xem trước bang-chung-2.jpg" }));
    expect(await screen.findByRole("img", { name: "bang-chung-2.jpg" })).toBeTruthy();
    expect(blob).toHaveBeenCalledWith("ap_x", "f2", expect.anything());
    blob.mockRestore();
  });

  it("preview_files sai shape bị bỏ, không có nút", () => {
    render(<PlannedActionsPanel approval={approvalWith([{ ...ACTION, actor: "runner", actor_name: "a",
      preview_files: [{ filename: "x.png" }, null] }])} />);
    expect(screen.queryByTestId("planned-files")).toBeNull();
  });
});

describe("PlannedActionsPanel — việc chỉ chạy khi từ chối (#2361)", () => {
  const WRITE = { ...ACTION, step_id: "s06kc[0]", tool: "jira_update_issue", actor: "item", actor_name: "a",
    action_text: "Cập nhật thông tin của ticket", lines: ["PL: GORIC · Hạn: 31/12/2026"] };
  const REJECT = { ...ACTION, step_id: "s05kr_jira_update_issue[0]", tool: "jira_update_issue", actor: "item", actor_name: "a",
    action_text: "Gắn người từ chối làm người phụ trách", lines: ["Người phụ trách: A · Monitor: A"], on_reject: true };

  it("hàng on_reject tách thành dòng 'Nếu từ chối: …', không lẫn danh sách khi Duyệt", () => {
    render(<PlannedActionsPanel approval={approvalWith([WRITE, REJECT])} />);
    const approveLines = screen.getAllByTestId("planned-lines").map((n) => n.textContent);
    expect(approveLines).toEqual(["PL: GORIC · Hạn: 31/12/2026"]);
    expect(screen.getByTestId("planned-on-reject").textContent).toBe("Nếu từ chối: Gắn người từ chối làm người phụ trách");
    expect(screen.queryByText("Nếu từ chối: không thực hiện các việc này.")).toBeNull();
  });

  it("hàng on_reject không có câu nào ⇒ câu chung, không bao giờ in server.tool", () => {
    render(<PlannedActionsPanel approval={approvalWith([WRITE, { ...ACTION, step_id: "r[0]", actor: "item", actor_name: "a", on_reject: true }])} />);
    expect(screen.getByTestId("planned-on-reject").textContent).toBe("Nếu từ chối: Thực hiện một thao tác của quy trình");
  });
  it("không có hàng on_reject ⇒ giữ dòng 'không thực hiện các việc này'", () => {
    render(<PlannedActionsPanel approval={approvalWith([WRITE])} />);
    expect(screen.queryByTestId("planned-on-reject")).toBeNull();
    expect(screen.getByText("Nếu từ chối: không thực hiện các việc này.")).toBeTruthy();
  });
});
