import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApprovalList } from "@/components/approvals/ApprovalList";
import type { Approval } from "@/lib/approvalsApi";
import { fmtDateTime } from "@/lib/format";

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
    // #2152: icon ưu tiên đứng đầu dòng TIÊU ĐỀ thay icon trạng thái; dòng phụ chỉ còn chữ.
    const titleRow = screen.getByText("[AUTO ASSIGN][TADS-1] Gắn trường monitor").parentElement;
    expect(titleRow?.querySelector('svg[data-priority="High"]')).toBeTruthy();
    expect(line.querySelector("svg")).toBeNull();
  });

  it("mức ưu tiên lạ ⇒ chữ vẫn hiện, không có biểu tượng (#2151)", () => {
    renderList([row({
      title: "[AUTO ASSIGN][TADS-2] Gắn trường monitor",
      ticket_view: { issue_key: "TADS-2", title: "Đơn huỷ", priority: "P9" },
    })]);
    screen.getByText("P9 · TADS-2 · Đơn huỷ");
    // Mức lạ ⇒ giữ icon trạng thái ở đầu tiêu đề, không có icon ưu tiên.
    const titleRow = screen.getByText("[AUTO ASSIGN][TADS-2] Gắn trường monitor").parentElement;
    expect(titleRow?.querySelector("svg[data-priority]")).toBeNull();
    expect(titleRow?.querySelector("svg")).toBeTruthy();
  });

  it("ticket_view có monitor ⇒ hiện dòng Monitor; vắng ⇒ không hiện (#2144)", () => {
    renderList([row({ title: "Phiếu A", ticket_view: { issue_key: "TADS-3", title: "Đơn lỗi", monitor: "svc.monitor" } })]);
    expect(screen.getByText("Monitor: svc.monitor")).toBeTruthy();
    renderList([row({ title: "Phiếu B", ticket_view: { issue_key: "TADS-4", title: "Đơn khác" } })]);
    expect(screen.getAllByText(/^Monitor:/)).toHaveLength(1);
  });

  it("phiếu không có ticket_view ⇒ không thêm dòng", () => {
    renderList([row({ title: "Phiếu thường" })]);
    expect(screen.queryByText(/·/)).toBeNull();
  });

  it("#2259 D-2: dòng hiện thời điểm surfaced_at (phiếu được đẩy lên), vắng ⇒ created_at", () => {
    const created = "2026-11-01T08:00:00Z";
    const surfaced = "2026-11-18T05:00:00Z";
    renderList([{ ...row({ title: "Phiếu đẩy lên" }), created_at: created, surfaced_at: surfaced }]);
    expect(screen.getByText(fmtDateTime(surfaced))).toBeTruthy();
    expect(screen.queryByText(fmtDateTime(created))).toBeNull();
    renderList([{ ...row({ title: "Phiếu thường" }), created_at: created, surfaced_at: null }]);
    expect(screen.getByText(fmtDateTime(created))).toBeTruthy();
  });

  it("#2156: phiếu chờ người phụ trách đăng ký PAT ⇒ viền + nền vàng (token) + huy hiệu", () => {
    renderList([{ ...row({ title: "Gắn Monitor TADS-1" }),
      actor_readiness: { ready: false, missing: [{ actor: "anhhh30", system: "jira", system_label: "Jira" }] },
    } as Approval]);
    expect(screen.getByText("Chờ người phụ trách đăng ký PAT")).toBeTruthy();
    const item = screen.getByRole("listitem");
    expect(item.getAttribute("data-waiting-pat")).toBe("true");
    expect(item.className).toContain("border-status-warn");
    expect(item.className).not.toContain("border-line");
  });

  it("#2156: ready=true hoặc khoá vắng ⇒ dòng như cũ", () => {
    renderList([{ ...row({ title: "A" }), actor_readiness: { ready: true, missing: [] } } as Approval]);
    expect(screen.queryByText("Chờ người phụ trách đăng ký PAT")).toBeNull();
    expect(screen.getByRole("listitem").className).toContain("border-line");
  });
});

describe("ApprovalList — chặn quét lại ticket (spec approvals-rejected-block-failed-runs R-2)", () => {
  const rejected = (scan_block?: Approval["scan_block"]): Approval => ({
    ...row({ title: "Phiếu bị từ chối" }), status: "rejected", decided_by: "nv.duyet", scan_block,
  });

  it("phiếu có scan_block ⇒ hiện nhãn + nút ở dòng, ngoài nút mở phiếu", () => {
    renderList([rejected({ status: "active", item_key: "TADS-9", blocked_at: "2026-11-19T08:00:00Z", can_release: true })]);
    expect(screen.getByText("Đang dừng quét ticket")).toBeTruthy();
    const release = screen.getByRole("button", { name: "Cho quét lại ticket TADS-9" });
    expect(release.closest("button[aria-label^='Mở phiếu duyệt']")).toBeNull();
  });

  it("can_release=false ⇒ chỉ nhãn; không có scan_block ⇒ không thêm gì", () => {
    renderList([
      rejected({ status: "active", item_key: "TADS-9", blocked_at: "2026-11-19T08:00:00Z", can_release: false }),
      { ...rejected(), approval_id: "ap_2" },
    ]);
    expect(screen.getAllByText("Đang dừng quét ticket")).toHaveLength(1);
    expect(screen.queryByRole("button", { name: /Cho quét lại/ })).toBeNull();
  });
});
describe("ApprovalList — dòng ticket khi thiếu tiêu đề / tập (R-3, OQ-2, R-9)", () => {
  it("thiếu tiêu đề có ưu tiên ⇒ 'ưu tiên · mã'; chỉ mã ⇒ mã", () => {
    renderList([row({ title: "Phiếu A", ticket_view: { issue_key: "TADS-7", priority: "High" } })]);
    screen.getByText("High · TADS-7");
    renderList([row({ title: "Phiếu B", ticket_view: { issue_key: "TADS-8" } })]);
    screen.getByText("TADS-8");
  });
  it("phiếu tập ⇒ 'N ticket: …' cắt ở 3 mã", () => {
    renderList([row({ title: "Phiếu C", ticket_view: { issue_keys: ["A-1", "B-2", "C-3", "D-4", "E-5"] } })]);
    screen.getByText("5 ticket: A-1, B-2, C-3 và 2 ticket khác");
  });
  it("danh sách không hiện mô tả hay dòng ghi nhận", () => {
    const { container } = renderList([row({
      title: "Phiếu D",
      ticket_view: { issue_key: "TADS-9", title: "Lỗi", description: "MÔ TẢ RIÊNG", captured_at: "2026-11-19T07:05:12+00:00" },
    })]);
    expect(container.textContent).not.toContain("MÔ TẢ RIÊNG");
    expect(container.textContent).not.toContain("ghi nhận lúc");
    screen.getByText("TADS-9 · Lỗi");
  });
});
