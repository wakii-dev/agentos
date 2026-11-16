import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApprovalList } from "@/components/approvals/ApprovalList";
import type { Approval } from "@/lib/approvalsApi";

function row(payload: Record<string, unknown>): Approval {
  return { approval_id: "ap_1", run_id: "run_1", step_id: "s05_approval", status: "pending", payload };
}

function renderList(items: Approval[]) {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <ApprovalList items={items} onOpen={() => {}} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("ApprovalList — tiêu đề ticket trên dòng chờ duyệt", () => {
  it("phiếu có ticket_view.title ⇒ dòng hiện mã + tiêu đề ticket", () => {
    renderList([row({
      title: "[AUTO ASSIGN][TADS-1] Gắn trường monitor",
      ticket_view: { issue_key: "TADS-1", title: "Voucher hoàn điểm sai" },
    })]);
    expect(screen.getByText("TADS-1 · Voucher hoàn điểm sai")).toBeTruthy();
  });

  it("ticket_view có priority ⇒ mức ưu tiên đứng đầu dòng ticket (#2151)", () => {
    renderList([row({
      title: "[AUTO ASSIGN][TADS-1] Gắn trường monitor",
      ticket_view: { issue_key: "TADS-1", title: "Voucher hoàn điểm sai", priority: "High" },
    })]);
    const line = screen.getByText("High · TADS-1 · Voucher hoàn điểm sai");
    // Biểu tượng kiểu Jira (mũi tên lên) đứng ngay trước chữ, trên cùng dòng.
    expect(line.parentElement?.querySelector('svg[data-priority="High"]')).toBeTruthy();
  });

  it("mức ưu tiên lạ ⇒ chữ vẫn hiện, không có biểu tượng (#2151)", () => {
    renderList([row({
      title: "[AUTO ASSIGN][TADS-2] Gắn trường monitor",
      ticket_view: { issue_key: "TADS-2", title: "Đơn huỷ", priority: "P9" },
    })]);
    const line = screen.getByText("P9 · TADS-2 · Đơn huỷ");
    expect(line.parentElement?.querySelector("svg[data-priority]")).toBeNull();
  });

  it("phiếu không có ticket_view ⇒ không thêm dòng", () => {
    renderList([row({ title: "Phiếu thường" })]);
    expect(screen.queryByText(/·/)).toBeNull();
  });
});
