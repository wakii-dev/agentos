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

describe("PlannedActionsPanel — người duyệt ≠ tài khoản thực hiện (approver-executor-split R-5)", () => {
  it("mỗi hành động hiện 'Người duyệt: bạn · Thực hiện bằng tài khoản: <owner>'", () => {
    render(<PlannedActionsPanel approval={approvalWith([{ ...ACTION, actor: "owner", actor_name: "ams.lead" }])} />);
    expect(screen.getByTestId("planned-roles").textContent).toBe(
      "Người duyệt: bạn · Thực hiện bằng tài khoản: ams.lead",
    );
  });

  it("chiến lược approver_pat ⇒ thực hiện bằng tài khoản của chính người duyệt", () => {
    render(<PlannedActionsPanel approval={approvalWith([{ ...ACTION, actor: "approver", actor_name: "" }])} />);
    expect(screen.getByTestId("planned-roles").textContent).toBe(
      "Người duyệt: bạn · Thực hiện bằng tài khoản của bạn (người bấm duyệt)",
    );
  });

  it("vai cần tên mà thiếu tên ⇒ 'chưa xác định', không in tên rỗng", () => {
    render(<PlannedActionsPanel approval={approvalWith([{ ...ACTION, actor: "owner", actor_name: "" }])} />);
    expect(screen.getByTestId("planned-roles").textContent).toBe(
      "Người duyệt: bạn · Chưa xác định được tài khoản thực hiện",
    );
  });

  it("item_actor_pat ⇒ mỗi ticket một dòng, đứng tên người phụ trách của chính ticket đó", () => {
    const rows = [
      { ...ACTION, step_id: "s05[0]", server: "jira-write", tool: "jira_add_comment", actor: "item",
        actor_name: "anhhh30 (AnhHH30@fpt.com)", ticket: "TADS-1", ticket_url: "",
        arguments: { issue_key: "TADS-1", body: "Ticket TADS-1 đã hơn 5 phút chưa có trao đổi mới." } },
      { ...ACTION, step_id: "s05[1]", server: "jira-write", tool: "jira_add_comment", actor: "item",
        actor_name: "", ticket: "TADS-2", ticket_url: "", arguments: { issue_key: "TADS-2" } },
    ];
    render(<PlannedActionsPanel approval={approvalWith(rows)} />);
    const roles = screen.getAllByTestId("planned-roles").map((n) => n.textContent);
    expect(roles).toEqual([
      "Người duyệt: bạn · Thực hiện bằng tài khoản của người phụ trách ticket: anhhh30 (AnhHH30@fpt.com)",
      "Người duyệt: bạn · Chưa xác định được tài khoản thực hiện",
    ]);
    expect(screen.getByText("Ticket TADS-1 đã hơn 5 phút chưa có trao đổi mới.")).toBeTruthy();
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

describe("PlannedActionsPanel — phiếu đã huỷ vì ca làm kết thúc (#2111)", () => {
  it("không ghi 'Người duyệt: Hệ thống' cho phiếu không ai quyết định", () => {
    const cancelled = { ...approvalWith([{ ...ACTION, actor: "owner", actor_name: "ams.lead" }]),
      status: "cancelled", decided_by: "system:run_ended" } as Approval;
    render(<PlannedActionsPanel approval={cancelled} />);
    expect(screen.getByTestId("planned-roles").textContent).not.toContain("Hệ thống");
  });
});

describe("PlannedActionsPanel — chỉ hiện điều người duyệt cần (#2361, ams-use-case-contract R-12)", () => {
  const LABELED = {
    step_id: "s06c", server: "jira-write", tool: "jira_update_issue", conditional: false,
    arguments: { issue_key: "FADS-1", fields: "{'customfield_10530': 1}" }, ticket: "FADS-1", ticket_url: "",
    actor: "item", actor_name: "a", label: "Ghi trường lên ticket", action_text: "Cập nhật thông tin của ticket",
    lines: ["Sẽ cập nhật: PL · Người phụ trách · Hạn · Monitor"],
  };
  it("hiện MỘT câu chính + dòng chi tiết; tool, tham số, tài khoản thực hiện nằm trong <details> gập mặc định", () => {
    render(<PlannedActionsPanel approval={approvalWith([LABELED])} />);
    expect(screen.getByTestId("planned-action").textContent).toBe("Cập nhật thông tin của ticket");
    expect(screen.getByTestId("planned-lines").textContent).toBe("Sẽ cập nhật: PL · Người phụ trách · Hạn · Monitor");
    const details = screen.getByTestId("planned-technical") as HTMLDetailsElement;
    expect(details.open).toBe(false);
    expect(details.textContent).toContain("jira-write.jira_update_issue");
    expect(details.textContent).toContain("customfield_10530");
    expect(details.contains(screen.getByTestId("planned-roles"))).toBe(true);
    expect(screen.getByTestId("planned-lines").textContent).not.toContain("customfield_");
  });
  it("luồng chính (ngoài 'Chi tiết kỹ thuật') không có tên công cụ, tham số hay dòng 'Thực hiện bằng tài khoản'", () => {
    const { container } = render(<PlannedActionsPanel approval={approvalWith([LABELED])} />);
    const details = screen.getByTestId("planned-technical");
    const main = (container.textContent ?? "").replace(details.textContent ?? "", "");
    expect(main).not.toMatch(/jira_update_issue|issue_key|Thực hiện bằng tài khoản|Người duyệt/);
    expect(main).not.toContain("Chỉ chạy khi thoả điều kiện");
  });
  it("việc chưa có nhãn (unlabeled) ⇒ câu chung ở luồng chính; hàng kỹ thuật cũ vẫn có, trong phần gập", () => {
    render(<PlannedActionsPanel approval={approvalWith([{ ...ACTION, actor: "owner", actor_name: "x", unlabeled: true }])} />);
    expect(screen.getByTestId("planned-action").textContent).toBe("Thực hiện một thao tác của quy trình");
    const details = screen.getByTestId("planned-technical") as HTMLDetailsElement;
    expect(details.open).toBe(false);
    expect(details.textContent).toContain("jira-admin.add_user_to_group");
    expect(details.textContent).toContain("ams-dev");
  });
  it("unlabeled mà bước có tiêu đề (action_text) ⇒ luồng chính dùng tiêu đề", () => {
    render(<PlannedActionsPanel approval={approvalWith([{ ...ACTION, actor: "owner", actor_name: "x", unlabeled: true,
      action_text: "Thêm người vào nhóm quyền" }])} />);
    expect(screen.getByTestId("planned-action").textContent).toBe("Thêm người vào nhóm quyền");
  });
  it("phiếu cũ (không có action_text) ⇒ câu chính là dòng đọc được đầu tiên, không lặp lại ở dòng chi tiết", () => {
    const old = { ...LABELED, action_text: undefined, lines: ["Sẽ ghi lên Jira: PL", "Dòng hai"] };
    render(<PlannedActionsPanel approval={approvalWith([old])} />);
    expect(screen.getByTestId("planned-action").textContent).toBe("Sẽ ghi lên Jira: PL");
    expect(screen.getByTestId("planned-lines").textContent).toBe("Dòng hai");
  });
  it("điều kiện: câu đã khai ⇒ hiện câu đó; conditional mà chưa khai ⇒ câu chung; không conditional ⇒ không có", () => {
    const { rerender } = render(<PlannedActionsPanel approval={approvalWith([
      { ...LABELED, conditional: true, condition_text: "Chỉ khi ticket chưa có Monitor" }])} />);
    expect(screen.getByTestId("planned-condition").textContent).toBe("Chỉ khi ticket chưa có Monitor");
    rerender(<PlannedActionsPanel approval={approvalWith([{ ...LABELED, conditional: true }])} />);
    expect(screen.getByTestId("planned-condition").textContent).toBe("Có thể không thực hiện, tuỳ dữ liệu của ticket");
    rerender(<PlannedActionsPanel approval={approvalWith([LABELED])} />);
    expect(screen.queryByTestId("planned-condition")).toBeNull();
  });
});
describe("PlannedActionsPanel — việc chỉ chạy khi từ chối (#2361)", () => {
  const WRITE = { ...ACTION, step_id: "s06kc[0]", tool: "jira_update_issue", actor: "item", actor_name: "a",
    action_text: "Cập nhật thông tin của ticket", lines: ["Sẽ cập nhật: PL"] };
  const REJECT = { ...ACTION, step_id: "s05kr_jira_update_issue[0]", tool: "jira_update_issue", actor: "item", actor_name: "a",
    action_text: "Gắn người từ chối làm người phụ trách", lines: ["Sẽ cập nhật: Người phụ trách · Monitor"], on_reject: true };

  it("hàng on_reject tách thành dòng 'Nếu từ chối: …', không lẫn danh sách khi Duyệt", () => {
    render(<PlannedActionsPanel approval={approvalWith([WRITE, REJECT])} />);
    const approveLines = screen.getAllByTestId("planned-lines").map((n) => n.textContent);
    expect(approveLines).toEqual(["Sẽ cập nhật: PL"]);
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
