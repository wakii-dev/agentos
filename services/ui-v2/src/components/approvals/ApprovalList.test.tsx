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

  it("ticket_view có monitor ⇒ hiện dòng «Monitor hiện tại trên ticket» (#2144, #3287 R-7); vắng ⇒ không hiện", () => {
    renderList([row({ title: "Phiếu A", ticket_view: { issue_key: "TADS-3", title: "Đơn lỗi", monitor: "svc.monitor" } })]);
    expect(screen.getByText("Monitor hiện tại trên ticket: svc.monitor")).toBeTruthy();
    renderList([row({ title: "Phiếu B", ticket_view: { issue_key: "TADS-4", title: "Đơn khác" } })]);
    expect(screen.getAllByText(/^Monitor hiện tại trên ticket:/)).toHaveLength(1);
  });

  it("#3287 R-8: payload.step_label ⇒ dòng tên bước dưới tiêu đề; hai phiếu cùng tiêu đề vẫn phân biệt được", () => {
    const { container } = renderList([
      { ...row({ title: "[TADS-5] - WF-W1-02", step_label: " Xác nhận Monitor " }), approval_id: "ap_m" },
      { ...row({ title: "[TADS-5] - WF-W1-02", step_label: "Kết luận ticket" }), approval_id: "ap_c" },
    ]);
    const labels = Array.from(container.querySelectorAll('[data-testid="approval-step-label"]'));
    expect(labels.map((el) => el.textContent)).toEqual(["Xác nhận Monitor", "Kết luận ticket"]);
    expect(labels[0].getAttribute("data-i18n")).toBe("user-content");
    expect(labels[0].className).toContain("text-muted");
  });

  it.each([[undefined], [""], ["   "], [7], ["Phiếu E"]])("#3287 R-8: step_label %j (vắng / rỗng / sai kiểu / trùng tiêu đề) ⇒ không có dòng", (bad) => {
    const { container } = renderList([row({ title: "Phiếu E", step_label: bad })]);
    expect(container.querySelector('[data-testid="approval-step-label"]')).toBeNull();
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

describe("ApprovalList — dòng phiếu gửi thư (spec approval-mail-row-reject-note R-1, R-2, R-3)", () => {
  const CREATED = "2026-12-17T02:12:00Z";
  const SUBJECT = "[Request - Data] Hỗ trợ xuất data";
  const VIEW = { to: ["an@example.com", "binh@example.com"], subject: SUBJECT, ticket_key: "TADS-68989" };
  const mailRow = (over: Partial<Approval> = {}, view: Record<string, unknown> = VIEW): Approval => ({
    ...row({
      title: "Duyệt gửi thư", summary: `Gửi thư tới an@example.com: ${SUBJECT}`, mail_view: view, submittedBy: "bot.ams",
    }),
    approver_role: "ams", created_at: CREATED, ...over,
  });
  const openButton = (container: HTMLElement) => container.querySelector("button[aria-label^='Mở phiếu duyệt']") as HTMLElement;
  const text = (container: HTMLElement, id: string) => container.querySelector(`[data-testid="${id}"]`)?.textContent;

  it("chờ duyệt, có mã ticket ⇒ đúng ba dòng: [MÃ] - Duyệt gửi thư, Tiêu đề, To; không người duyệt / người gửi / giờ", () => {
    const { container } = renderList([mailRow()]);
    const button = openButton(container);
    expect(button.children).toHaveLength(3);
    expect(button.children[0].textContent).toBe("[TADS-68989] - Duyệt gửi thư");
    expect(text(container, "mail-subject-line")).toBe(`Tiêu đề: ${SUBJECT}`);
    expect(text(container, "mail-to-line")).toBe("To: an@example.com, binh@example.com");
    for (const gone of [/Người duyệt/, /Người gửi/, /bot\.ams/]) expect(container.textContent).not.toMatch(gone);
    expect(container.textContent).not.toContain(fmtDateTime(CREATED));
    expect(container.querySelector('[data-testid="mail-decided-line"]')).toBeNull();
    expect(container.querySelector('[data-testid="mail-warnings"]')).toBeNull();
    expect(screen.queryByText(/^Tới /)).toBeNull(); // dòng phụ cũ "Tới a, b · tiêu đề" đã thay
  });

  it("không có mã ticket (hoặc sai dạng) ⇒ tiêu đề chỉ là Duyệt gửi thư", () => {
    const first = renderList([mailRow({}, { ...VIEW, ticket_key: null })]);
    expect(openButton(first.container).children[0].textContent).toBe("Duyệt gửi thư");
    first.unmount();
    const second = renderList([mailRow({}, { ...VIEW, ticket_key: "TADS 68989" })]);
    expect(openButton(second.container).children[0].textContent).toBe("Duyệt gửi thư");
  });

  it("cột phải giữ nguyên: trạng thái, Chỉ xem, Chờ PAT, Xem ca làm", () => {
    const { container } = renderList([mailRow({
      can_decide: false,
      actor_readiness: { ready: false, missing: [{ actor: "anhhh30", system: "jira", system_label: "Jira" }] },
    } as Partial<Approval>)]);
    for (const label of ["Chờ duyệt", "Chỉ xem", "Chờ người phụ trách đăng ký PAT", "Xem ca làm →"]) {
      expect(container.textContent).toContain(label);
    }
  });

  it.each([
    ["đã duyệt", "approved", "Đã duyệt bởi nguyen.van.a"],
    ["đã từ chối", "rejected", "Từ chối bởi nguyen.van.a"],
  ])("phiếu %s ⇒ thêm dòng thứ tư: người quyết định + giờ như danh sách đang hiện", (_name, status, sentence) => {
    const { container } = renderList([mailRow({ status, decided_by: "nguyen.van.a" })]);
    expect(openButton(container).children).toHaveLength(4);
    expect(text(container, "mail-decided-line")).toBe(`${sentence} · ${fmtDateTime(CREATED)}`);
    expect(container.textContent).not.toMatch(/Người duyệt|Người gửi/);
  });

  it("đã duyệt nhưng chưa biết ai quyết định ⇒ dòng thứ tư chỉ còn giờ", () => {
    const { container } = renderList([mailRow({ status: "approved", decided_by: null })]);
    expect(text(container, "mail-decided-line")).toBe(fmtDateTime(CREATED));
  });

  it("phiếu có cảnh báo ⇒ chỉ khi có mới hiện thêm (rủi ro, vượt ngưỡng, bên ngoài, quorum)", () => {
    const { container } = renderList([mailRow({
      escalated: true, required: 2, approvals: 1,
      payload: { ...mailRow().payload, risk: "high", egress_bindings: [{ server: "jira", tool: "add_comment", external_content: true }] },
    } as Partial<Approval>)]);
    const warnings = container.querySelector('[data-testid="mail-warnings"]') as HTMLElement;
    expect(warnings).toBeTruthy();
    for (const label of ["Rủi ro cao", "Vượt ngưỡng", "Nội dung từ bên ngoài", "Đã 1/2 người duyệt"]) {
      expect(warnings.textContent).toContain(label);
    }
    expect(warnings.querySelectorAll(":scope > span:empty")).toHaveLength(0);
  });

  it("sắp hết hạn ⇒ có cảnh báo hạn + dòng tô vàng; phiếu huỷ ⇒ có lý do huỷ", () => {
    const soon = renderList([mailRow({ expiring_soon: true } as Partial<Approval>)]);
    expect(soon.container.querySelector('[data-testid="approval-expiring"]')).toBeTruthy();
    expect(soon.container.querySelector("li")?.className).toContain("border-status-warn");
    soon.unmount();
    const cancelled = renderList([mailRow({ status: "cancelled", cancel_reason: "run_ended" })]);
    expect(text(cancelled.container, "approval-cancel-reason")).toBe("Ca làm đã kết thúc");
    expect(cancelled.container.querySelector('[data-testid="mail-decided-line"]')).toBeNull();
  });

  it("thiếu người nhận hoặc tiêu đề ⇒ ghi «chưa có»", () => {
    const noTo = renderList([mailRow({}, { subject: "Chỉ có tiêu đề" })]);
    expect(text(noTo.container, "mail-to-line")).toBe("To: chưa có");
    expect(text(noTo.container, "mail-subject-line")).toBe("Tiêu đề: Chỉ có tiêu đề");
    noTo.unmount();
    const noSubject = renderList([mailRow({}, { to: ["an@example.com"] })]);
    expect(text(noSubject.container, "mail-subject-line")).toBe("Tiêu đề: chưa có");
  });

  it("dòng dài bị cắt bằng «…» (truncate) và aria-label gồm tiêu đề phiếu, tiêu đề thư, người nhận", () => {
    const { container } = renderList([mailRow()]);
    for (const id of ["mail-subject-line", "mail-to-line"]) {
      expect(container.querySelector(`[data-testid="${id}"]`)?.className).toContain("truncate");
    }
    expect(openButton(container).getAttribute("aria-label")).toBe(
      `Mở phiếu duyệt: [TADS-68989] - Duyệt gửi thư — Tiêu đề: ${SUBJECT} — To: an@example.com, binh@example.com`,
    );
  });

  it("hai phiếu thư cùng ticket khác người nhận ⇒ nút mở có tên khác nhau", () => {
    const { container } = renderList([
      mailRow({ approval_id: "ap_1" }, { ...VIEW, to: ["an@example.com"] }),
      mailRow({ approval_id: "ap_2" }, { ...VIEW, to: ["binh@example.com"] }),
    ]);
    const names = Array.from(container.querySelectorAll("button[aria-label^='Mở phiếu duyệt']")).map((b) => b.getAttribute("aria-label"));
    expect(new Set(names).size).toBe(2);
  });
});
