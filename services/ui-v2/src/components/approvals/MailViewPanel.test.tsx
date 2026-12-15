/**
 * Phiếu duyệt GỬI THƯ (spec approval-mail-card R-3..R-5): khối "Thư sẽ gửi", ghi chú, tiêu đề ngắn trong
 * hộp quyết định và dòng phụ trong danh sách. Phiếu KHÁC không đổi: xem `approvalOtherCardsUnchanged.test.tsx`.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApprovalDecisionDialog } from "@/components/approvals/ApprovalDecisionDialog";
import { ApprovalList } from "@/components/approvals/ApprovalList";
import { MailViewPanel } from "@/components/approvals/MailViewPanel";
import type { Approval } from "@/lib/approvalsApi";

vi.mock("@/lib/approvalAmendments", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/approvalAmendments")>();
  return { ...actual, approvalAmendmentsApi: { options: vi.fn().mockResolvedValue({ items: [] }), labels: vi.fn().mockResolvedValue({}) } };
});

const REF = "minio://agentos-ci/tenants/long_chau/mcp/jira-files/ingest/run_x/Test.xlsx";
const SUBJECT = "[Request - Data - THUỐC] Hỗ trợ xuất data";
const MAIL: Approval = {
  approval_id: "ap_m", run_id: "run_m", step_id: "approve_send", status: "pending",
  payload: {
    title: "Duyệt gửi thư",
    summary: `Gửi thư tới dieppnn@fpt.com, b@fpt.com: ${SUBJECT}`,
    mail_view: {
      to: ["dieppnn@fpt.com", "b@fpt.com"], cc: ["thuyptt45@fpt.com"], subject: SUBJECT, attachments: [REF],
      note: "Không cần confirm: Reporter được miễn.\nLink ticket: https://reqs.frt.vn/browse/TADS-1",
    },
  },
};

function wrap(node: React.ReactNode) {
  return (
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>{node}</MemoryRouter>
    </QueryClientProvider>
  );
}

describe("MailViewPanel", () => {
  it("mỗi thông tin một dòng; địa chỉ thành chip; tệp chỉ hiện TÊN", () => {
    render(<MailViewPanel approval={MAIL} />);
    const panel = screen.getByTestId("mail-view");
    expect(within(panel).getByText("Thư sẽ gửi nếu bạn đồng ý")).toBeTruthy();
    expect(within(panel).getByText("dieppnn@fpt.com")).toBeTruthy();
    expect(within(panel).getByText("b@fpt.com")).toBeTruthy();
    expect(within(panel).getByText("thuyptt45@fpt.com")).toBeTruthy();
    expect(within(panel).getByText(SUBJECT)).toBeTruthy();
    expect(within(panel).getByText("Tệp đính kèm (1)")).toBeTruthy();
    expect(within(panel).getByText("Test.xlsx")).toBeTruthy();
    expect(document.body.textContent).not.toContain("minio://");
  });

  it("CC và tệp trống ⇒ 'Không có'", () => {
    render(<MailViewPanel approval={{ ...MAIL, payload: { mail_view: { to: ["a@x.vn"], subject: "S" } } }} />);
    const panel = screen.getByTestId("mail-view");
    expect(within(panel).getAllByText("Không có")).toHaveLength(2);
    expect(screen.queryByTestId("mail-note")).toBeNull();
  });

  it("ghi chú giữ xuống dòng và link http(s) bấm được", () => {
    render(<MailViewPanel approval={MAIL} />);
    const note = screen.getByTestId("mail-note");
    expect(within(note).getByText("Ghi chú từ quy trình")).toBeTruthy();
    expect(note.querySelector("p")?.className).toContain("whitespace-pre-line");
    const link = within(note).getByRole("link", { name: "https://reqs.frt.vn/browse/TADS-1" });
    expect(link.getAttribute("target")).toBe("_blank");
    expect(link.getAttribute("rel")).toContain("noopener");
  });

  it("không có mail_view hợp lệ ⇒ không render gì", () => {
    const { container } = render(<MailViewPanel approval={{ ...MAIL, payload: { title: "T", summary: "S" } }} />);
    expect(container.innerHTML).toBe("");
  });
});

describe("Hộp quyết định + danh sách của phiếu gửi thư", () => {
  it("hộp: tiêu đề ngắn, có khối thư, KHÔNG in đoạn summary dài", async () => {
    render(wrap(<ApprovalDecisionDialog approval={MAIL} onClose={() => {}} onDecide={() => {}} />));
    expect(await screen.findByText("Duyệt gửi thư")).toBeTruthy();
    expect(screen.getByTestId("mail-view")).toBeTruthy();
    expect(screen.queryByText(`Gửi thư tới dieppnn@fpt.com, b@fpt.com: ${SUBJECT}`)).toBeNull();
    expect(screen.getByRole("button", { name: "Đồng ý duyệt" })).toBeTruthy(); // ghi chú + nút giữ nguyên
  });

  it("danh sách: dòng phụ 'Tới … · tiêu đề' và aria-label phân biệt được các phiếu thư", () => {
    render(wrap(<ApprovalList items={[MAIL]} onOpen={() => {}} />));
    expect(screen.getByTestId("mail-line").textContent).toBe(`Tới dieppnn@fpt.com, b@fpt.com · ${SUBJECT}`);
    expect(screen.getByRole("button", { name: `Mở phiếu duyệt: Duyệt gửi thư — Tới dieppnn@fpt.com, b@fpt.com · ${SUBJECT}` })).toBeTruthy();
  });
});
