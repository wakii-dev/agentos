import { describe, expect, it } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApprovalList } from "@/components/approvals/ApprovalList";
import { ApprovalStateFilterBar } from "@/components/approvals/ApprovalStateFilter";
import type { Approval } from "@/lib/approvalsApi";
import { hoursLeft } from "@/lib/approvalsPageApi";

function row(extra: Partial<Approval>): Approval {
  return { approval_id: "ap_1", run_id: "run_1", step_id: "s1", status: "pending", payload: { title: "Phiếu A" }, ...extra };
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

describe("approvals-pagination-expiry — hạn duyệt trên dòng phiếu", () => {
  it("phiếu chờ sắp hết hạn ⇒ dòng tô vàng (token status-warn) + số giờ còn lại", () => {
    const due = new Date(Date.now() + 5 * 3_600_000 - 60_000).toISOString();
    const { container } = renderList([row({ expiring_soon: true, expires_at: due })]);
    const li = container.querySelector("li")!;
    expect(li.getAttribute("data-expiring")).toBe("true");
    expect(li.className).toContain("border-status-warn");
    expect(screen.getByTestId("approval-expiring").textContent).toBe("Còn 5 giờ, quá hạn phiếu sẽ tự huỷ");
  });

  it("phiếu chờ chưa tới hạn ⇒ không tô vàng, không có dòng hạn", () => {
    const { container } = renderList([row({ expiring_soon: false })]);
    expect(container.querySelector("li")!.getAttribute("data-expiring")).toBeNull();
    expect(screen.queryByTestId("approval-expiring")).toBeNull();
  });

  it.each([
    ["expired", "Hết hạn duyệt (quá 7 ngày)"],
    ["run_ended", "Ca làm đã kết thúc"],
  ] as const)("phiếu Đã huỷ (%s) ⇒ nêu lý do", (reason, text) => {
    renderList([row({ status: "cancelled", cancel_reason: reason, decided_by: "system:x" })]);
    expect(screen.getByTestId("approval-cancel-reason").textContent).toBe(text);
  });

  it("hoursLeft làm tròn lên, không âm, null khi không có hạn", () => {
    const now = Date.parse("2026-11-24T00:00:00Z");
    expect(hoursLeft(row({ expires_at: "2026-11-24T01:30:00Z" }), now)).toBe(2);
    expect(hoursLeft(row({ expires_at: "2026-11-23T00:00:00Z" }), now)).toBe(0);
    expect(hoursLeft(row({}), now)).toBeNull();
  });
});

describe("approvals-pagination-expiry — lọc trạng thái tab Tất cả", () => {
  it("bấm Đã huỷ ⇒ bật lọc; bấm lại ⇒ tắt", () => {
    const seen: string[][] = [];
    const { rerender } = render(<ApprovalStateFilterBar value={[]} onChange={(v) => seen.push(v)} />);
    fireEvent.click(screen.getByRole("button", { name: "Đã huỷ" }));
    expect(seen.at(-1)).toEqual(["cancelled"]);
    rerender(<ApprovalStateFilterBar value={["cancelled"]} onChange={(v) => seen.push(v)} />);
    expect(screen.getByRole("button", { name: "Đã huỷ" }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "Đã huỷ" }));
    expect(seen.at(-1)).toEqual([]);
  });
});
