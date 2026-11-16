import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { TicketViewPanel } from "@/components/approvals/TicketViewPanel";
import { approvalTitle, type Approval } from "@/lib/approvalsApi";
import { ticketViewOf } from "@/lib/approvalTicketView";

function approvalWith(payload: Record<string, unknown>): Approval {
  return { approval_id: "ap_x", run_id: "run_x", step_id: "s05_approval", status: "pending", payload };
}

const VIEW = {
  issue_key: "TADS-1001",
  title: "Lỗi thanh toán ví",
  priority: "High",
  reporter: "Nguyễn Văn A",
  status: "Open",
};

describe("TicketViewPanel — khối chỉ-đọc Thông tin ticket (ams-w1-02-approval-ticket-view R-3)", () => {
  it("đủ trường ⇒ hiện đủ nhãn + giá trị, không có ô nhập/nút", () => {
    render(<TicketViewPanel approval={approvalWith({ ticket_view: VIEW })} />);
    const box = screen.getByTestId("ticket-view");
    for (const s of ["Thông tin ticket", "Tiêu đề", "Lỗi thanh toán ví", "Mức ưu tiên", "High",
      "Người tạo", "Nguyễn Văn A", "Trạng thái", "Open", "Mã ticket", "TADS-1001"]) {
      expect(box.textContent).toContain(s);
    }
    expect(box.querySelector("input, textarea, select, button")).toBeNull();
  });

  it("có monitor ⇒ hiện dòng Monitor; vắng/rỗng ⇒ không hiện dòng", () => {
    const { unmount } = render(<TicketViewPanel approval={approvalWith({ ticket_view: { ...VIEW, monitor: "svc.monitor" } })} />);
    expect(screen.getByTestId("ticket-view").textContent).toContain("Monitorsvc.monitor");
    unmount();
    render(<TicketViewPanel approval={approvalWith({ ticket_view: { ...VIEW, monitor: "  " } })} />);
    expect(screen.getByTestId("ticket-view").textContent).not.toContain("Monitor");
    expect(ticketViewOf(approvalWith({ ticket_view: { ...VIEW, monitor: 7 } }))?.monitor).toBeNull();
  });

  it("GĐ-1 không có dòng Epic (OQ-5), kể cả khi payload có epic", () => {
    render(<TicketViewPanel approval={approvalWith({ ticket_view: { ...VIEW, epic: "EP-1" } })} />);
    expect(screen.getByTestId("ticket-view").textContent).not.toMatch(/epic|EP-1/i);
  });

  it.each([null, "", "   ", 42])("trường vắng/sai kiểu (%j) ⇒ dòng đó hiện 'chưa có'", (bad) => {
    render(<TicketViewPanel approval={approvalWith({ ticket_view: { ...VIEW, reporter: bad } })} />);
    const box = screen.getByTestId("ticket-view");
    expect(box.textContent).toContain("chưa có");
    expect(box.textContent).toContain("Lỗi thanh toán ví");
  });

  it("không có ticket_view ⇒ không render khối (phiếu khác không đổi)", () => {
    const { container } = render(<TicketViewPanel approval={approvalWith({ title: "Phiếu khác" })} />);
    expect(container.innerHTML).toBe("");
  });

  it("mọi trường hiển thị đều rỗng ⇒ ẩn cả khối", () => {
    expect(ticketViewOf(approvalWith({ ticket_view: { title: " ", status: null, epic: "EP-1" } }))).toBeNull();
    expect(ticketViewOf(approvalWith({ ticket_view: "TADS-1" }))).toBeNull();
  });

  it("R-2: ticket_view không đổi tiêu đề hộp phiếu", () => {
    const base = { title: "W1-02 · TADS-1001", summary: "AMS xác nhận" };
    expect(approvalTitle(approvalWith({ ...base, ticket_view: VIEW }), "Quy trình")).toBe(
      approvalTitle(approvalWith(base), "Quy trình"),
    );
    expect(approvalTitle(approvalWith({ ticket_view: VIEW }), null)).toBe(approvalTitle(approvalWith({}), null));
  });
});
