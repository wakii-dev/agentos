import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { PlannedActionsPanel } from "@/components/approvals/PlannedActionsPanel";
import type { Approval } from "@/lib/approvalsApi";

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

  it("không có planned_actions ⇒ không render", () => {
    const { container } = render(<PlannedActionsPanel approval={approvalWith(undefined)} />);
    expect(container.textContent).toBe("");
  });
});
